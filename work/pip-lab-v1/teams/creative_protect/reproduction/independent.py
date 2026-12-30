"""PIP-168 independent offline event reconstruction. No project imports."""
import csv
from datetime import date, timedelta
from fractions import Fraction as Q
from hashlib import sha256
from io import StringIO
from itertools import accumulate
import json
from math import floor
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
PLAN = HOME.parent
SOURCE = PLAN.parent / "vibe_cross" / "Prices.csv"
REFERENCE = PLAN.parent / "replication20" / "common_clock"
FIRST, LAST = date(2023, 11, 1), date(2026, 11, 30)
CAPITAL, PRINCIPAL = 8_000_000, 620_000
FEES = {"standard": (20, 3_100), "stress": (50, 6_200)}
RULES = {"sma": None, "hold": None, "half": Q(1, 2), "three_quarters": Q(3, 4)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def read_csv(file):
    with file.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def candles(rows):
    data = []
    for i, row in enumerate(rows):
        day = FIRST + timedelta(days=i)
        require(day <= LAST and row["date"] == day.isoformat(), f"missing or disordered bar at {day}")
        o, h, l, c = (Q(row[field]) for field in ("open", "high", "low", "close"))
        require(0 < l <= min(o, c) <= max(o, c) <= h, f"invalid OHLC at {day}")
        data.append((day.isoformat(), o, l, c))
    require(len(data) == 1126 and data[-1][0] == LAST.isoformat(), "missing final prices")
    return data


def signals(data):
    # At each open i, rolling totals end at i-1 and i-2.
    cumulative = list(accumulate((item[3] for item in data), initial=Q(0)))

    def diff(n):
        return 5 * (cumulative[n] - cumulative[n - 20]) - 2 * (cumulative[n] - cumulative[n - 50])

    moves = {}
    for i in range(61, len(data)):
        old, new = diff(i - 1), diff(i)
        if old <= 0 < new:
            moves[i] = "up"
        if old >= 0 > new:
            moves[i] = "down"
    return moves


def simulate(case, rule, data, moves):
    bp, fixed = FEES[case]
    reserved = PRINCIPAL + 2 * fixed
    price_factor = Q(10_000 - bp, 10_000) ** 2
    limit = RULES[rule]
    passive = rule == "hold"
    calendar = range(61, len(data))
    balance, previous_exit = CAPITAL, 60
    trades, book, rejected, blocked = [], {}, set(), set()
    entries = [61] if passive else [i for i in calendar if moves.get(i) == "up"]

    # Examine each eligible lot from its own entry until its first valid sale.
    for start in entries:
        if start <= previous_exit:
            blocked.add(start)
            continue
        allowed = min(820_000, balance // 10)
        if reserved > allowed:
            rejected.add(start)
            continue
        opened, buy, _, _ = data[start]
        stop = buy * Q(85, 100)
        best, request = None, None
        for i in range(start, len(data)):
            day, opening, low, close = data[i]
            if not passive and i > start and opening <= stop:
                price, reason, phase = opening, "gap", "open"
            elif not passive and i > start and moves.get(i) == "down":
                price, reason, phase = opening, "cross", "open"
            elif request is not None:
                price, reason, phase = opening, "profit", "open"
            elif not passive and low <= stop:
                price, reason, phase = stop, "stop", "day"
            elif i == len(data) - 1:
                price, reason, phase = close, "end", "close"
            else:
                mark = floor(PRINCIPAL * close / buy * price_factor) - reserved
                best = mark if best is None else max(mark, best)
                if limit is not None and best >= 62_000 and mark <= limit * best:
                    request = day
                book[i] = (mark, reserved, "none", "none", int(i == start), best, int(request is not None))
                continue
            raw = PRINCIPAL * price / buy
            proceeds = floor(raw * price_factor)
            net = proceeds - reserved
            book[i] = (net, 0, reason, phase, int(i == start), None, 0)
            trades.append(dict(case=case, rule=rule, entry_date=opened, exit_date=day, reason=reason,
                               exit_phase=phase, net=net, cost=floor(raw) - proceeds + 2 * fixed,
                               gross_sale=floor(raw), after_rate=proceeds, fixed_both=2 * fixed,
                               balance_before=balance, balance_after=balance + net,
                               exposed_days=i - start + 1, permitted=allowed, reserved=reserved,
                               below_min_buy=int(PRINCIPAL < 5_000_000), below_min_sale=int(raw < 5_000_000),
                               best_prior_close=best, requested_on=request))
            previous_exit, balance = i, balance + net
            break
        else:
            raise ValueError(f"unpriced exit for {opened} in {rule}")

    # Independently accrue settlements by sale date and marks by observation date.
    settled, daily = CAPITAL, []
    for i in calendar:
        day = data[i][0]
        net, reserve, reason, phase, entry, peak, trigger = book.get(i, (0, 0, "none", "none", 0, None, 0))
        equity = settled + net
        if reserve == 0:
            settled = equity
        daily.append(dict(case=case, rule=rule, date=day, settled=settled, equity=equity,
                          held_at_close=int(reserve > 0), exposed=int(i in book), free_cash=settled - reserve,
                          entry=entry, exit=reason, exit_phase=phase, denied=int(i in rejected),
                          blocked=int(i in blocked), reserved=reserve, best_net=peak, requested=trigger))
    require(settled == balance and not daily[-1]["held_at_close"], "unsettled calendar")
    require(sum(d["exposed"] for d in daily) == sum(t["exposed_days"] for t in trades), "overlap")
    return daily, trades


def summarize(daily, trades):
    last_equity, last_cash, peak, decline = CAPITAL, CAPITAL, CAPITAL, Q(0)
    periods = {}
    for year in ("2024", "2025", "2026"):
        rows = [r for r in daily if r["date"].startswith(year)]
        lots = [r for r in trades if r["exit_date"].startswith(year)]
        for row in rows:
            peak = max(peak, row["equity"])
            decline = min(decline, Q(row["equity"], peak) - 1)
        periods[year] = dict(value=rows[-1]["equity"] - last_equity,
                             settled=rows[-1]["settled"] - last_cash, sales=len(lots),
                             held_at_boundary=rows[-1]["held_at_close"])
        require(periods[year]["settled"] == sum(t["net"] for t in lots), "sale attribution")
        last_equity, last_cash = rows[-1]["equity"], rows[-1]["settled"]
    best = max([0] + [t["net"] for t in trades])
    return dict(final=last_cash, net=last_cash - CAPITAL, sales=len(trades), best=best,
                excluding_best_net=last_cash - CAPITAL - best, cost=sum(t["cost"] for t in trades),
                drawdown_pct=round(float(decline * 100), 8), years=periods,
                wins=sum(t["net"] > 0 for t in trades), exits_unpriced=0, entries_unpriced=0,
                below_min_buys=sum(t["below_min_buy"] for t in trades),
                below_min_sales=sum(t["below_min_sale"] for t in trades),
                profit_sales=sum(t["reason"] == "profit" for t in trades),
                gap_sales=sum(t["reason"] == "gap" for t in trades),
                **{field: sum(r[field] for r in daily) for field in ("denied", "blocked", "exposed", "requested")})


def reconcile(rows, name, keys):
    prior = read_csv(REFERENCE / name)
    fields = sorted(set(prior[0]) & set(rows[0]))
    key = lambda r: tuple(r[k] for k in keys)
    subset = [r for r in rows if r["rule"] in ("sma", "hold")]
    baseline = {key(r): r for r in subset}
    require(len(subset) == len(baseline) == len(prior) == len({key(r) for r in prior}), "control count")
    for row in prior:
        own = baseline[key(row)]
        for field in fields:
            require(row[field] == str(own[field]), f"control difference in {field} at {key(row)}")
    return dict(rows=len(prior), fields=fields, comparisons=len(prior) * len(fields))


def negative_checks(prices, data, moves):
    trials = {
        "omitted_exit": [r for r in prices if r["date"] != "2025-01-06"],
        "missing_last_close": prices[:-1],
        "duplicate_date": prices[:100] + prices[99:],
        "zero_open": [dict(r, open="0") if i == 61 else r for i, r in enumerate(prices)],
        "inverted_range": [dict(r, high=r["low"], low=r["high"]) if i == 300 else r for i, r in enumerate(prices)],
    }
    for name, altered in trials.items():
        try:
            candles(altered)
        except ValueError:
            continue
        raise ValueError(f"accepted {name}")
    test_moves = signals(data[:650])
    require(test_moves == {i: v for i, v in moves.items() if i < 650}, "signal depends on later prices")
    return list(trials) + ["signal_prefix"]


def as_csv(rows):
    text = StringIO()
    writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode()


def as_json(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def run():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    require(sys.argv[1:] in (["check"], ["write"]), "select check or write")
    freeze = (PLAN / "Freeze.json").read_bytes()
    sources = json.loads(freeze)["sha256"]
    for path, expected in sources.items():
        require(sha((PLAN / path).read_bytes()) == expected, f"frozen input changed: {path}")
    prices = read_csv(SOURCE)
    data = candles(prices)
    moves = signals(data)
    checks = negative_checks(prices, data, moves)
    daily, sales, summaries, pairs = [], [], {}, []
    for case in FEES:
        summaries[case] = {}
        base = {}
        for rule in RULES:
            days, lots = simulate(case, rule, data, moves)
            daily.extend(days)
            sales.extend(lots)
            out = summarize(days, lots)
            summaries[case][rule] = out
            index = {t["entry_date"]: t for t in lots}
            if rule == "sma":
                base = index
            elif RULES[rule]:
                diffs = []
                for key in sorted(base.keys() & index.keys()):
                    delta = index[key]["net"] - base[key]["net"]
                    diffs.append(delta)
                    pairs.append(dict(case=case, rule=rule, entry_date=key, base_exit=base[key]["exit_date"],
                                      variant_exit=index[key]["exit_date"], difference=delta))
                out["unmatched"] = sorted(base.keys() ^ index.keys())
                out["paired_improvement"] = sum(diffs)
                out["without_best_improvement"] = sum(diffs) - max([0] + diffs)
    controls = {"daily": reconcile(daily, "Daily.csv", ["case", "rule", "date"]),
                "sales": reconcile(sales, "Trades.csv", ["case", "rule", "entry_date"])}
    payload = {"Daily.csv": as_csv(daily), "Trades.csv": as_csv(sales),
               "Paired.csv": as_csv(pairs), "Summary.json": as_json(summaries)}
    receipt = dict(task="PIP-168", frozen_sha256=sha(freeze), input_sha256=sources,
                   code_sha256=sha(Path(__file__).read_bytes()), reconstructed_days=len(daily),
                   reconstructed_sales=len(sales), price_rows=len(prices), controls=controls,
                   tests=checks, output_sha256={k: sha(v) for k, v in payload.items()})
    payload["Receipt.json"] = as_json(receipt)
    for name, content in payload.items():
        path = HOME / name
        if sys.argv[1] == "write":
            with path.open("xb") as output:
                output.write(content)
        else:
            require(path.read_bytes() == content, f"result mismatch {name}")
    print(f"{len(daily)} account dates and {len(sales)} sales. Controls matched across {sum(t['comparisons'] for t in controls.values())} fields.")


if __name__ == "__main__":
    run()
