"""PIP-246 sizing. Apply pre-committed sale fractions and dollar purchases to daily dollar exposures."""
from pathlib import Path
import csv
import hashlib
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def orders(dollars, portfolio, weights, rate):
    total = dollars + sum(portfolio.values())
    needs = {s: w * total - portfolio.get(s, 0) for s, w in weights.items()}
    planned = {s: n for s, n in needs.items() if n >= 25}
    if not planned or dollars <= len(planned):
        return {}
    # The budget and all demand are fixed one close before the fill.
    gross = sum(planned.values())
    available = min(gross, (dollars - len(planned)) / (1. + rate))
    return {s: available * n / gross for s, n in planned.items()}


def simulate(sequence, weights, key, cost, rate, offset, length):
    dollars = high = 40_000
    worst = fees = returns = 0.
    portfolio = {}
    for month in range(offset, offset + length):
        planned = weights[month]
        total = dollars + sum(portfolio.values())
        sell_fraction = {}
        for s, amount in portfolio.items():
            reduction = amount - planned.get(s, 0.) * total
            if s not in planned:
                sell_fraction[s] = 1.
            elif reduction >= 25:
                sell_fraction[s] = reduction / amount
        assert all(0 < z <= 1 for z in sell_fraction.values())
        blocked = 0.
        buy_day = 3 if sell_fraction else 0
        for j, (date, factors) in enumerate(sequence[month]):
            if j == buy_day:
                buys = orders(dollars + blocked, portfolio, planned, rate)
            # Sizing is complete before accessing any same-day return.
            before = sum(portfolio.values())
            for s in portfolio:
                portfolio[s] *= factors[s]
            returns += sum(portfolio.values()) - before
            if j == 0:
                for s, fraction in sell_fraction.items():
                    amount = fraction * portfolio[s]
                    charge = 1. + rate * amount
                    blocked += amount - charge
                    fees += charge
                    if fraction == 1:
                        del portfolio[s]
                    else:
                        portfolio[s] -= amount
                assert dollars + blocked >= -1e-7
            if j == buy_day:
                dollars += blocked
                blocked = 0.
                for s, amount in buys.items():
                    charge = 1. + rate * amount
                    dollars -= charge + amount
                    fees += charge
                    portfolio[s] = portfolio.get(s, 0.) + amount
            invested = sum(portfolio.values())
            gross = dollars + blocked + invested
            assert dollars >= -1e-7 and abs(40_000 + returns - fees - gross) < 1e-6
            liquidation = gross - len(portfolio) - rate * invested
            assert liquidation > 0
            high = max(high, liquidation)
            worst = max(worst, (high - liquidation) / high)
        assert blocked == 0
    for s in list(portfolio):
        amount = portfolio.pop(s)
        charge = 1. + rate * amount
        dollars += amount - charge
        fees += charge
    assert not portfolio and abs(liquidation - dollars) < 1e-6 and abs(40_000 + returns - fees - dollars) < 1e-6
    return [key, cost, sequence[offset][0][0][:7], length, dollars, worst]


def main():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    src = HERE.parent / "returns.py"
    baseline = HERE.parent / "Paths.csv"
    assert digest(src) == "ab84072c849fb4c5de81594a3eac7b1c9652be6ba871fb17e4748297ea894cc5"
    assert digest(baseline) == "4964da0cec5af8152bbeeae90eeb29603a490c325d19b20f052e32362a1db956"
    old = runpy.run_path(str(src))
    calendar, past = old["load"]()
    targets, _ = old["build_targets"](calendar, past)
    keys = [*old["PAIRS"], "prior", "equal", "spy", "qqq"]
    runs = [(0, 126)] + [(i, 12) for i in range(115)]
    data = [simulate(calendar, targets[k], k, c, rate, first, size)
            for k in keys for c, rate in old["RATES"].items() for first, size in runs]
    assert len(data) == 7424
    with baseline.open(encoding="ascii") as f:
        lookup = {(r["key"], r["cost"], r["start"], int(r["months"])): float(r["cash"])
                  for r in csv.DictReader(f)}
    info = dict(total=len(data))
    for cost in old["RATES"]:
        valid = [r for r in data if r[1] == cost]
        balances = {r[0]: r[4] for r in valid if r[3] == 126}
        annual = [r for r in valid if r[3] == 12]
        assert len(annual) == 3680
        diff = {k: balances[k] - lookup[k, cost, "2016-01", 126] for k in keys}
        assert max(abs(r[4] - lookup[tuple(r[:4])]) for r in valid if r[0] in ("spy", "qqq")) < 1e-5
        info[cost] = dict(leader=max(old["PAIRS"], key=balances.get),
            lowest_nvda=min(balances[k] for k in old["PAIRS"] if "NVDA" in k),
            highest_without_nvda=max(balances[k] for k in old["PAIRS"] if "NVDA" not in k),
            annual_goal=sum(r[4] >= 88000 for r in annual), best_annual=max(r[4] for r in annual),
            full_balances={k: balances[k] for k in ("GOOGL+NVDA","prior","equal","spy","qqq")},
            changes={k: diff[k] for k in ("GOOGL+NVDA","prior","equal","spy","qqq")},
            worst_change=min((v, k) for k,v in diff.items()), best_change=max((v,k) for k,v in diff.items()))
    out = HERE / "Paths.csv"
    with out.open("w", encoding="ascii", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("key cost start months cash drawdown".split())
        writer.writerows(data)
    info["hashes"] = {n: digest(HERE / n) for n in ["review.py", "Plan.md", "Paths.csv", "../returns.py", "../Paths.csv"]}
    (HERE / "Results.json").write_text(json.dumps(info, indent=2) + "\n", encoding="ascii")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
