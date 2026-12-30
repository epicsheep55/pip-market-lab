"""PIP-168. Offline continuous BTC exposure with close-only gain protection."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
PRICES = ROOT / "../vibe_cross/Prices.csv"
REFERENCE = ROOT / "../replication20/common_clock"
FUNDS, LOT, ARM, LIMIT, VENUE = 8_000_000, 620_000, 62_000, 820_000, 5_000_000
COSTS = {"standard": (20, 3100), "stress": (50, 6200)}
KEEP = {"half": 2, "three_quarters": 3}  # numerator over 4
PERIODS = {2024: "development", 2025: "validation", 2026: "later"}


class Bar(NamedTuple):
    date: str
    open: F
    high: F
    low: F
    close: F


def read_prices(path=PRICES, first="2023-11-01", last="2026-11-30"):
    with Path(path).open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        if next(rows, None) != list(Bar._fields):
            raise ValueError("missing header")
        bars = [Bar(d, F(o), F(h), F(l), F(c)) for d, o, h, l, c in rows]
    validate(bars, first, last)
    return bars


def validate(bars, first, last):
    expected = date.fromisoformat(first)
    for b in bars:
        if b.date != str(expected):
            raise ValueError(f"expected {expected}, found {b.date}. Withhold results, including exits")
        if not 0 < b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high:
            raise ValueError("invalid daily prices " + b.date)
        expected += timedelta(days=1)
    if expected != date.fromisoformat(last) + timedelta(days=1):
        raise ValueError(f"incomplete price history at {expected}. Withhold results, including exits")


def money(entry, price, case):
    bp, fixed = COSTS[case]
    gross_exact = LOT * F(price) / F(entry)
    gross = int(gross_exact)
    after = int(gross_exact * F(10000 - bp, 10000)**2)
    return dict(gross_sale=gross, after_rate=after, fixed_both=2 * fixed,
                net=after - 2 * fixed - LOT, cost=gross - after + 2 * fixed)


def trigger(rule, best, net):
    return rule in KEEP and best >= ARM and 4 * net <= KEEP[rule] * best


def quote(x):
    return format(Decimal(x.numerator) / Decimal(x.denominator), ".10f")


def simulate(bars, case, rule, delay=1, start=61):
    """One closed account. Dates are contiguous and prices are exact fractions."""
    assert rule in ("sma", "hold", *KEEP) and delay in (1, 2)
    assert len(bars) > start >= 51
    validate(bars, bars[0].date, bars[-1].date)
    hold = rule == "hold"
    reserved = LOT + COSTS[case][1] * 2
    cumulative = [0]
    for b in bars:
        cumulative.append(cumulative[-1] + b.close)

    def sign_at_open(i):
        return 5 * (cumulative[i] - cumulative[i-20]) - 2 * (cumulative[i] - cumulative[i-50])

    days, trades = [], []
    cash, lot, due = FUNDS, None, None
    for i in range(start, len(bars)):
        b = bars[i]
        prev, now = sign_at_open(i - 1), sign_at_open(i)
        signal = ("flat" if hold else "up" if prev <= 0 < now else
                  "down" if prev >= 0 > now else "flat")
        pending = due is not None
        carried = lot is not None
        blocked, down_flat = int(carried and signal == "up"), int(not carried and signal == "down")
        buy = not carried and ((hold and i == start) or signal == "up")
        permitted = min(LIMIT, cash // 10)
        denied = int(buy and reserved > permitted)
        opened = int(buy and not denied)
        if opened:
            lot = dict(entry_date=b.date, entry_price=quote(b.open),
                       balance_before=cash, permitted=permitted, reserved=reserved,
                       best_date="", best_close_net=None, arm_date="", trigger_date="",
                       trigger_net=None, trigger_peak=None)
            entry, opened_index, due = b.open, i, None
            stop = entry * F(85, 100)
        exposed = int(lot is not None)
        reason = phase = "none"
        if carried and not hold and b.open <= stop:
            reason, phase, price = ("gap" if b.open < stop else "stop"), "open", b.open
        elif carried and signal == "down":
            reason, phase, price = "cross", "open", b.open
        elif carried and due == i:
            reason, phase, price = "protect", "open", b.open
        elif exposed and not hold and b.low <= stop:
            reason, phase, price = "stop", "day", stop
        elif exposed and i == len(bars) - 1:
            reason, phase, price = "end", "close", b.close
        if reason != "none":
            sale = money(entry, price, case)
            cash += sale["net"]
            trades.append(dict(case=case, rule=rule, delay=delay, **lot, exit_date=b.date,
                               reason=reason, exit_phase=phase, exit_price=quote(price),
                               exposed_days=i - opened_index + 1, **sale, balance_after=cash,
                               below_min_buy=int(LOT < VENUE), below_min_sale=int(sale["gross_sale"] < VENUE)))
            lot, due = None, None
        held, requested = int(lot is not None), 0
        mark, best = None, None
        if held:
            mark = money(entry, b.close, case)["net"]
            if lot["best_close_net"] is None or mark > lot["best_close_net"]:
                lot.update(best_close_net=mark, best_date=b.date)
            best = lot["best_close_net"]
            if rule in KEEP and best >= ARM and not lot["arm_date"]:
                lot["arm_date"] = b.date
            if due is None and trigger(rule, best, mark):
                requested, due = 1, i + delay
                lot.update(trigger_date=b.date, trigger_net=mark, trigger_peak=best)
        days.append(dict(year=int(b.date[:4]), case=case, rule=rule, delay=delay, date=b.date,
                         signal=signal, entry=opened, exit=reason, exit_phase=phase,
                         equity=cash + (mark or 0), settled=cash, exposed=exposed,
                         held_at_close=held, reserved=reserved * held, free_cash=cash - reserved * held,
                         blocked=blocked, denied=denied, down_flat=down_flat,
                         close_net=mark, best_close_net=best, pending_at_open=int(pending),
                         request_at_close=requested))
    assert lot is None and due is None
    assert sum(d["entry"] for d in days) == len(trades)
    assert sum(d["exposed"] for d in days) == sum(t["exposed_days"] for t in trades)
    assert sum(t["net"] for t in trades) == cash - FUNDS
    assert min(d["free_cash"] for d in days) >= 0
    return days, trades


def summary(days, trades):
    peak, peak_day = FUNDS, "start"
    worst, dd_period = F(0), ("start", "start")
    for d in days:
        if d["equity"] > peak:
            peak, peak_day = d["equity"], d["date"]
        dd = F(d["equity"], peak) - 1
        if dd < worst:
            worst, dd_period = dd, (peak_day, d["date"])
    counts = {k: sum(d[k] for d in days)
              for k in ("exposed", "held_at_close", "blocked", "denied", "down_flat", "request_at_close")}
    totals = {k: sum(t[k] for t in trades)
              for k in ("gross_sale", "cost", "net", "below_min_buy", "below_min_sale")}
    best = max([0] + [t["net"] for t in trades])
    exits = Counter(t["reason"] for t in trades)
    assert totals["gross_sale"] - totals["cost"] - len(trades) * LOT == totals["net"]
    return dict(**counts, **totals, days=len(days), ending=days[-1]["settled"],
                entries=sum(d["entry"] for d in days), closed=len(trades),
                wins=sum(t["net"] > 0 for t in trades), losses=sum(t["net"] < 0 for t in trades),
                ties=sum(t["net"] == 0 for t in trades), largest_gain=best,
                without_best=totals["net"] - best, exit_counts=dict(exits),
                armed=sum(bool(t["arm_date"]) for t in trades),
                closed_proceeds_net_of_both_costs=totals["gross_sale"] - totals["cost"],
                missing_entries=0, missing_exits=0, open_final=days[-1]["held_at_close"],
                gap_stops=exits["gap"], peak=dd_period[0], trough=dd_period[1],
                max_drawdown_pct=round(float(worst * 100), 8))


def periods(days, trades):
    previous = {"equity": FUNDS, "settled": FUNDS}
    rows = []
    for year, label in PERIODS.items():
        sample = [d for d in days if d["year"] == year]
        sales = [t for t in trades if t["exit_date"].startswith(str(year))]
        last = sample[-1]
        rows.append(dict(case=last["case"], rule=last["rule"], delay=last["delay"], period=label, year=year,
                         start=sample[0]["date"], end=last["date"], days=len(sample),
                         entries=sum(d["entry"] for d in sample), sales=len(sales),
                         exposed=sum(d["exposed"] for d in sample), cost=sum(t["cost"] for t in sales),
                         settled_change=last["settled"] - previous["settled"],
                         value_change=last["equity"] - previous["equity"],
                         end_unrealized=last["equity"] - last["settled"],
                         final_free_cash=last["free_cash"], ending_equity=last["equity"]))
        assert rows[-1]["settled_change"] == sum(t["net"] for t in sales)
        previous = last
    assert sum(r["value_change"] for r in rows) == sum(r["settled_change"] for r in rows)
    return rows


def compare_entries(variant, base):
    reference = {t["entry_date"]: t for t in base}
    candidate = {t["entry_date"]: t for t in variant}
    assert len(reference) == len(base) and len(candidate) == len(variant)
    pairs = []
    for key in sorted(set(reference) & set(candidate)):
        t, b = candidate[key], reference[key]
        assert t["entry_price"] == b["entry_price"]
        pairs.append(dict(case=t["case"], rule=t["rule"], delay=t["delay"], entry_date=key,
                          base_exit=b["exit_date"], candidate_exit=t["exit_date"], reason=t["reason"],
                          base_net=b["net"], candidate_net=t["net"], change=t["net"] - b["net"],
                          days_saved=b["exposed_days"] - t["exposed_days"]))
    diffs = [r["change"] for r in pairs]
    return pairs, dict(unmatched=sorted(set(reference) ^ set(candidate)), matched=len(pairs),
                       improved=sum(n > 0 for n in diffs), worsened=sum(n < 0 for n in diffs),
                       identical=diffs.count(0), incremental_net=sum(diffs),
                       largest_improvement=max([0] + diffs),
                       improvement_without_best=sum(diffs) - max([0] + diffs))


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def match_original(name, rows):
    prior = read_csv(REFERENCE / name)
    ours = [r for r in rows if r["rule"] in ("sma", "hold")]
    assert len(ours) == len(prior)
    fields = 0
    for actual, expected in zip(ours, prior, strict=True):
        for key in expected.keys() & actual.keys():
            assert str(actual[key]) == expected[key], (name, key, actual, expected)
            fields += 1
    return dict(rows=len(prior), fields=fields)


def csv_bytes(rows):
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode()


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def replay():
    bars = read_prices()
    assert len(bars) == 1126
    day_rows, trade_rows, period_rows, pair_rows = [], [], [], []
    results = {"units": "integer microdollars unless labelled", "bars": len(bars),
               "warmup": 61, "missing_days": 0, "cash_ending": FUNDS, "costs": {}}
    for case in COSTS:
        outcomes = {}
        for rule, delay in (("sma", 1), ("hold", 1), ("half", 1), ("three_quarters", 1),
                            ("half", 2), ("three_quarters", 2)):
            key = rule if delay == 1 else rule + "_delayed"
            days, trades = simulate(bars, case, rule, delay)
            item = summary(days, trades)
            spans = periods(days, trades)
            item["value_change"] = {p["period"]: p["value_change"] for p in spans}
            if rule == "sma":
                base = trades
            if rule in KEEP:
                pairs, paired = compare_entries(trades, base)
                pair_rows.extend(pairs)
                item["paired"] = paired
                item["lead_over_base"] = item["net"] - outcomes["sma"]["net"]
                item["lead_over_hold"] = item["net"] - outcomes["hold"]["net"]
                if not paired["unmatched"]:
                    assert paired["incremental_net"] == item["lead_over_base"]
                gates = dict(full=item["net"] > max(0, outcomes["sma"]["net"], outcomes["hold"]["net"]),
                             above_cash_and_hold_without_best=item["without_best"] > max(0, outcomes["hold"]["net"]),
                             advantage_without_best_change=not paired["unmatched"] and paired["improvement_without_best"] > 0,
                             complete=not (item["missing_entries"] or item["missing_exits"] or item["open_final"]),
                             minimum_verified=False, varied_markets=False, unseen=False)
                for p in spans[1:]:
                    k = p["period"]
                    gates[k] = p["value_change"] > max(0, *(outcomes[r]["value_change"][k] for r in ("sma", "hold")))
                    gates[k + "_100_sales"] = p["sales"] >= 100
                item.update(tests=gates, passed=all(gates.values()), diagnostic_only=delay == 2)
            outcomes[key] = item
            day_rows.extend(days)
            trade_rows.extend(trades)
            period_rows.extend(spans)
        results["costs"][case] = outcomes
    results["prior_match"] = {"daily": match_original("Daily.csv", day_rows),
                              "sales": match_original("Trades.csv", trade_rows)}
    out = {name: csv_bytes(rows) for name, rows in (("Daily.csv", day_rows), ("Trades.csv", trade_rows),
                                                     ("Periods.csv", period_rows), ("Paired.csv", pair_rows))}
    out["Summary.json"] = json_bytes(results)
    return out


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(cmd):
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use unoptimized Python 3.12")
    for rel, checksum in json.loads((ROOT / "Freeze.json").read_text())["sha256"].items():
        if sha(ROOT / rel) != checksum:
            raise ValueError(f"changed input {rel}. Withhold results, including any unpriced exits")
    here = {s: sha(ROOT / s) for s in ["Freeze.json", "replay.py"]}
    if cmd == "seal":
        with (ROOT / "Methods.json").open("xb") as f:
            f.write(json_bytes(dict(utc=datetime.now(UTC).isoformat(), sha256=here)))
        return
    assert cmd in ("build", "check")
    assert here == json.loads((ROOT / "Methods.json").read_text())["sha256"]
    outputs = replay()
    for rel, data in outputs.items():
        path = ROOT / rel
        if cmd == "build":
            with path.open("xb") as f:
                f.write(data)
        assert path.read_bytes() == data, rel
        print(rel, sha(path))


if __name__ == "__main__":
    main(sys.argv[1])
