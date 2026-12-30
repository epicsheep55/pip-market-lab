"""Independent reconstruction of PIP-273, using Decimal and discounted cash flows."""
from collections import defaultdict
from decimal import Decimal as D, getcontext
from itertools import accumulate, groupby, product
from operator import mul
from statistics import median
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import sys

from rates import read_checked

HERE = Path(__file__).resolve().parent
getcontext().prec = 45
P, T, EPS = D(40_000), D(48_000), D(".000001")
ZERO, ONE = D(0), D(1)
HORIZONS = (10, 20, 30, 40, 50)
PRICE = ("Base", "Stress")
# Weights in percent. The six columns are in the order of the NYU table.
WEIGHTS = {"Equity": (100,), "Bills": (0, 100), "Treasury": (0, 0, 100),
           "Baa": (0, 0, 0, 100), "House": (0, 0, 0, 0, 100),
           "Gold": (0, 0, 0, 0, 0, 100), "Balanced": (70, 0, 30),
           "NoEquity": (0, 40, 30, 30), "FourWay": (25, 25, 25, 0, 0, 25),
           "Reserve": (70, 30), "Cash": ()}
# Fees in basis points. The first figure is the one-time reduction.
FEES = {"Cash": ((0, 0), (0, 0)), "House": ((800, 100), (1_200, 200)),
        "Gold": ((100, 50), (300, 150)), "single": ((20, 25), (100, 100)),
        "mix": ((20, 40), (100, 125))}


def prices(label, stress, records):
    weights = WEIGHTS[label]
    assert sum(weights) == (0 if label == "Cash" else 100)
    code = label if label in FEES else "single" if weights[-1] == 100 else "mix"
    entry, recurring = FEES[code][stress]
    data = {}
    for year, (values, inflation) in records.items():
        if not weights:
            data[year] = ONE / (1 + inflation)
        else:
            net = sum(w * (1 + r) for w, r in zip(weights, values)) / 100
            data[year] = net * (10_000 - recurring) / 10_000
        assert data[year] > 0
    return (10_000 - entry) * P / 10_000, data


def first_match(booleans):
    return next((i for i, condition in enumerate(booleans, 1) if condition), None)


def peak_to_trough(series):
    highs = accumulate(series, max)
    return max((high - value) / high for high, value in zip(highs, series))


def grow(seed, factors):
    marks = [P, *list(accumulate(factors, mul, initial=seed))[1:]]
    gains = [now - prior for prior, now in zip(marks, marks[1:])]
    matches = [v >= T - EPS for v in gains]
    first_three = first_match(i >= 2 and all(matches[i-2:i+1]) for i in range(len(gains)))
    return dict(first_gain=first_match(matches), first_three=first_three,
                first_average=first_match(v >= P + age * T - EPS for age, v in enumerate(marks[1:], 1)),
                first_160k=first_match(v >= 160_000 - EPS for v in marks[1:]),
                growth_end=marks[-1], growth_losses=sum(v < -EPS for v in gains),
                worst_gain=min(gains), drawdown=peak_to_trough(marks))


def reverse_limits(initial, factors, target=T):
    """Solve inequalities in start-of-spending units, without iterating balances."""
    gross = list(accumulate(factors, mul, initial=ONE))
    discounts = [ONE / cumulative for cumulative in gross]
    cost = list(accumulate(discounts[:-1]))
    floors = [P * max(first, second) for first, second in zip(discounts, discounts[1:])]
    cap = ONE - discounts[-1]
    maximum = min((initial - floor) / unit for floor, unit in zip(floors, cost))
    maximum = min(maximum, initial * cap / cost[-1])
    floor_sum = max(floor + target * unit for floor, unit in zip(floors, cost))
    capital_sum = max(floor_sum, target * cost[-1] / cap) if cap > 0 else None
    return dict(capacity=max(ZERO, maximum) if maximum >= -D("1e-28") else None,
                required_floor=floor_sum, required_capital=capital_sum)


def forced(initial, factors, amount):
    residual = initial
    for factor in factors:
        residual -= amount
        if residual < P - EPS:
            return False, False
        residual *= factor
        if residual < P - EPS:
            return False, False
    return True, residual >= initial - EPS


def certify(initial, factors, limits):
    maximum, floor, capital = (limits[name] for name in ("capacity", "required_floor", "required_capital"))
    cent = D(".01")
    assert forced(floor, factors, T)[0]
    assert not forced(floor - cent, factors, T)[0]
    if capital is not None:
        assert forced(capital, factors, T)[1]
        # For growth factors barely above one, a cent at the start could be
        # less than 1e-6 at the endpoint. Test at least a one ppm change.
        assert not forced(capital * D(".999999"), factors, T)[1]
    else:
        assert not forced(max(floor, D(100_000_000)), factors, T)[1]
    if maximum is not None:
        assert forced(initial, factors, maximum)[1]
        assert not forced(initial, factors, maximum + cent)[1]
    else:
        assert not forced(initial, factors, ZERO)[1]


def spend(initial, factors):
    start = initial
    payments, profits, closes, observed = [], [], [], []
    for factor in factors:
        post = min(start, max(P, start - T))
        finish = factor * post
        payments.append(start - post)
        profits.append(finish - post)
        closes.append(finish)
        observed.extend((post, finish))
        start = finish
    full = [p >= T - EPS for p in payments]
    zeros = sum(p <= EPS for p in payments)
    floor = all(full) and min(observed) >= P - EPS
    keep = floor and closes[-1] >= initial - EPS
    earned = sum(p >= T - EPS for p in profits)
    assert abs(initial + sum(profits) - sum(payments) - closes[-1]) < EPS
    return dict(full=sum(full), partial=len(factors)-sum(full)-zeros, zero=zeros,
                streak=max((len(list(block)) for ok, block in groupby(full) if ok), default=0),
                paid=sum(payments), end=closes[-1], spend_earned=earned, low_close=min(closes),
                floor_kept=int(floor), capital_kept=int(keep), every_year=int(keep and earned == len(factors)),
                profit=closes[-1] + sum(payments) - P)


def cases(records):
    for cost, label in product(PRICE, WEIGHTS):
        stress = PRICE.index(cost)
        seed, returns = prices("Equity" if label == "Reserve" else label, stress, records)
        payout = prices(label, stress, records)[1]
        cash = prices("Cash", stress, records)[1]
        for years in HORIZONS:
            for start in range(1928, 2025 - years - 20):
                switch = start + years
                history = [returns[y] if y < switch else payout[y] for y in range(start, switch + 20)]
                strongest = history.index(max(history))
                for shock in (False, True):
                    sequence = history.copy()
                    deleted = None
                    if shock:
                        deleted = start + strongest
                        sequence[strongest] = cash[deleted]
                    growth = grow(seed, sequence[:years])
                    initial = growth["growth_end"]
                    factors = sequence[years:]
                    outcome = spend(initial, factors)
                    limits = reverse_limits(initial, factors)
                    certify(initial, factors, limits)
                    assert outcome["floor_kept"] == (initial >= limits["required_floor"] - EPS)
                    assert outcome["capital_kept"] == (limits["required_capital"] is not None and
                                                        initial >= limits["required_capital"] - EPS)
                    assert outcome["capital_kept"] == ((limits["capacity"] or 0) >= T - EPS)
                    yield dict(strategy=label, cost=cost, growth=years, start=start, removed=deleted,
                               **growth, **outcome, **limits)


def synthetic():
    assert reverse_limits(D(100_000), [ONE]*20) == dict(
        capacity=ZERO, required_floor=D(1_000_000), required_capital=None)
    assert reverse_limits(P, [D(".9")])["capacity"] is None
    short = spend(P + T, [D(".5"), D(3), ONE])
    assert (short["full"],short["zero"],short["partial"]) == (1,1,1)
    assert not short["floor_kept"]
    no_draw = spend(P, [ONE] * 20)
    assert no_draw["zero"] == 20 and no_draw["profit"] == 0
    losing = spend(D(1_000_000), [ONE] * 20)
    assert losing["floor_kept"] and not losing["capital_kept"] and losing["spend_earned"] == 0
    one = reverse_limits(D(528_000), [D("1.1")])
    assert abs(one["required_capital"] - 528_000) < EPS
    assert abs(one["capacity"] - T) < EPS
    early = spend(D(120_000), [D(".50"), D(2)])
    late = spend(D(120_000), [D(2), D(".50")])
    assert early["full"] == 1 and late["full"] == 2
    assert grow(P, [D("2.2"), D(2), D(2)])["first_three"] == 3
    assert grow(P - 1, [D("2.2")])["first_gain"] is None
    assert grow(P, [D(2), D(".50")])["drawdown"] == D(".50")
    assert grow(P, [D(2), D("1.7")])["first_average"] == 2
    print("Synthetic timing, thresholds, reversals, recovery and preservation tests passed.")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lock():
    assert sys.version_info[:2] == (3,12)
    assert file_hash(HERE.parent / "Plan.md") == "07ac952a9723d8a14a3157b5fee76f726b05343157a92a07e5f6419a13d57ef6"
    inputs = {"../Plan.md", "../private/histret.html", "../Source.json", "rates.py", "rebuild.py"}
    return {key: file_hash(HERE / key) for key in sorted(inputs)}


def reconstruct():
    assert lock() == json.loads((HERE / "Lock.json").read_text())["input_hashes"]
    records, checks = read_checked()
    ledger = list(cases(records))
    assert len(ledger) == 10_340
    return ledger, checks


def signature(ledger):
    # A deterministic hash of every reconstructed field, without a second copy of the panel.
    return hashlib.sha256(json.dumps(ledger, default=str, sort_keys=True).encode()).hexdigest()


def preliminary(ledger):
    blocks = defaultdict(list)
    for r in ledger:
        blocks[(r["growth"], r["strategy"], r["cost"], bool(r["removed"]))].append(r)
    output = []
    for (h, strategy, cost, removed), rows in sorted(blocks.items()):
        assert len(rows) == 77 - h
        output.append(dict(growth=h, strategy=strategy, cost=cost, best_year_replaced=removed, n=len(rows),
                           initial_gain=sum(r["first_gain"] == 1 for r in rows),
                           any_gain=sum(r["first_gain"] is not None for r in rows),
                           growth_median=float(median(r["growth_end"] for r in rows)),
                           capacity_median=float(median(r["capacity"] or 0 for r in rows)),
                           all_paid=sum(r["full"] == 20 for r in rows),
                           floor=sum(r["floor_kept"] for r in rows),
                           capital=sum(r["capital_kept"] for r in rows),
                           always=sum(r["every_year"] for r in rows)))
    return output


def write_once(name, body):
    with (HERE / name).open("x", encoding="utf8") as stream:
        json.dump(dict(time_utc=datetime.now(timezone.utc).isoformat(), **body), stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    synthetic()
    if sys.argv[1:] == ["lock"]:
        write_once("Lock.json", dict(input_hashes=lock(), python=sys.version.split()[0]))
    elif sys.argv[1:] in (["score"], ["verify"]):
        ledger, checks = reconstruct()
        digest = signature(ledger)
        summary = preliminary(ledger)
        if sys.argv[1] == "score":
            write_once("Frozen.json", dict(paths=len(ledger), source_checks=checks,
                                           ledger_sha256=digest, results=summary))
        else:
            frozen = json.loads((HERE / "Frozen.json").read_text())
            assert (digest, summary, checks) == (frozen["ledger_sha256"], frozen["results"], frozen["source_checks"])
        print(len(ledger), digest)
    else:
        assert sys.argv[1:] == ["test"]
        print(lock())
