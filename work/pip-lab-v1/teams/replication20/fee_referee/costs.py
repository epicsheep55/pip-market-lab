"""PIP-161. Rebuild BTC sales in exact arithmetic from retained daily candles."""

import csv
import hashlib
import io
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction as F
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "vibe_cross"
FIRST, LAST = date(2024, 1, 1), date(2026, 11, 30)
START = 8_000_000
LOT = 620_000
REFERENCE_MIN = 5_000_000
PINNED_RELEASE = "b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024"
PINNED_SOURCE_PLAN = "ed7df8b289ea936910436cf1a6425674c84eddfcbf0930e1e5b31b5f221fe180"
PINNED_FREEZE = "9ec7d6df568ec5338e79d04d8c78d505faa6524e9297ad7feb755df2ab6844fc"
CASES = {
    "standard": (20, 3100), "stress": (50, 6200), "zero": (0, 0),
    "standard_bp_stress_fixed": (20, 6200), "stress_bp_standard_fixed": (50, 3100),
}


def expect(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def records(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def inputs():
    freeze_data = (HERE.parent / "Freeze.json").read_bytes()
    expect(digest(freeze_data) == PINNED_FREEZE, "PIP-161 freeze changed")
    freeze = json.loads(freeze_data)
    expect(digest((HERE.parent / "Plan.md").read_bytes()) == freeze["plan_sha256"], "PIP-161 plan changed")
    data = {name: (SOURCE / name).read_bytes() for name in (
        "Plan.md", "Release.json", "Prices.csv", "Daily.csv", "Trades.csv", "Summary.json", "README.md")}
    hashes = {name: digest(raw) for name, raw in data.items()}
    expect(hashes == freeze["PIP-153"], "PIP-153 inputs changed")
    expect(hashes["Plan.md"] == PINNED_SOURCE_PLAN, "PIP-153 plan changed")
    expect(hashes["Release.json"] == PINNED_RELEASE, "PIP-153 release changed")
    pinned = json.loads(data["Release.json"])["files"]
    for name in ("Prices.csv", "Daily.csv", "Trades.csv", "Summary.json"):
        expect(hashes[name] == pinned[name], "Hash mismatch for " + name)
    return hashes, data


@dataclass(frozen=True)
class Bar:
    day: date
    open: F
    high: F
    low: F
    close: F


def candles(rows):
    bars = []
    expected = date(2023, 11, 1)
    for row in rows:
        bar = Bar(date.fromisoformat(row["date"]), *(F(row[k]) for k in ("open", "high", "low", "close")))
        expect(bar.day == expected, f"Unpriced, duplicate or out-of-order day at {expected}. Withhold.")
        expect(0 < bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high,
               f"Invalid OHLC at {bar.day}. Withhold.")
        bars.append(bar)
        expected += timedelta(days=1)
    expect(len(bars) == 1126 and bars[-1].day == LAST, "Incomplete history. Withhold.")
    return bars


def signals(bars):
    """At today's open compare yesterday's completed averages with the day before."""
    differences, out = [], {}
    closing = [b.close for b in bars]
    for i in range(50, len(bars)):
        differences.append(5 * sum(closing[i-20:i]) - 2 * sum(closing[i-50:i]))
        if i > 50 and bars[i].day >= FIRST:
            previous, latest = differences[-2:]
            out[bars[i].day] = ("up" if previous <= 0 < latest else
                                "down" if previous >= 0 > latest else "flat")
    return out


def budget_ok(cash, fixed):
    return LOT + 2 * fixed <= min(820_000, cash // 10)


def proceeds(buy, sell, bp, fixed):
    raw = LOT * sell / buy
    gross = raw // 1
    paid = (raw * F(10_000 - bp, 10_000) ** 2) // 1
    return {
        "gross_proceeds": gross, "proportional_drag": gross - paid, "fixed_drag": 2 * fixed,
        "proceeds_before_fixed": paid, "net": paid - LOT - 2 * fixed,
    }


def simulate(bars, signal, bp, fixed, hold=False):
    """No overlapping capital, no re-entry on a sale date. Retain a daily cash audit."""
    cash, buy, rows, daily = START, None, [], []
    for bar in bars:
        day = bar.day
        side = signal[day] if not hold else ("up" if day == bars[0].day else "flat")
        entered = blocked = skipped = 0
        reason, sell = "none", None
        if buy is not None:
            skipped = int(side == "up")
            stop = buy.open * F(17, 20)
            if not hold and bar.open <= stop:
                sell, reason = bar.open, "gap" if bar.open < stop else "stop"
            elif side == "down":
                sell, reason = bar.open, "cross"
        elif side == "up":
            if budget_ok(cash, fixed):
                buy, entered = bar, 1
            else:
                blocked = 1
        if buy is not None and sell is None:
            stop = buy.open * F(17, 20)
            if not hold and bar.low <= stop:
                sell, reason = stop, "stop"
            elif day == bars[-1].day:
                sell, reason = bar.close, "end"
        if sell is not None:
            values = proceeds(buy.open, sell, bp, fixed)
            rows.append({
                "entry_date": str(buy.day), "exit_date": str(day), "reason": reason, **values,
                "settled_before": cash, "settled_after": cash + values["net"],
                "crosses_year": int(day.year != buy.day.year),
                "loss_beyond_15_percent": int(values["net"] < -LOT * 15 // 100),
                "buy_below_reference": int(LOT < REFERENCE_MIN),
                "sale_below_reference": int(values["gross_proceeds"] < REFERENCE_MIN)})
            cash += values["net"]
            buy = None
        liquidation = proceeds(buy.open, bar.close, bp, fixed)["net"] if buy is not None else 0
        daily.append({"date": str(day), "signal": side if not hold else "flat", "entry": entered, "exit": reason,
                      "settled": cash, "equity": cash + liquidation,
                      "denied": blocked, "skipped_while_held": skipped})
    expect(buy is None and sum(d["entry"] for d in daily) == len(rows), "Unpriced exit. Withhold.")
    expect(cash == START + sum(r["net"] for r in rows), "Unreconciled cash.")
    return rows, daily


def concentration(rows):
    winners = [r for r in rows if r["net"] > 0]
    best = max(winners, key=lambda r: r["net"], default=None)
    gain = best["net"] if best else 0
    positive = sum(r["net"] for r in winners)
    gains = [r["net"] for r in rows]
    return {
        "closed": len(rows), "wins": len(winners), "losses": sum(v < 0 for v in gains),
        "ties": gains.count(0), "net": sum(gains), "positive_net_sum": positive,
        "negative_net_sum": sum(gains) - positive, "best_gain": gain,
        "best_entry": best["entry_date"] if best else None, "best_exit": best["exit_date"] if best else None,
        "best_percent_of_positive": round(100 * gain / positive, 8) if positive else None,
        "net_without_best": sum(gains) - gain,
    }


def aggregate(rows, daily):
    totals = concentration(rows)
    gross = sum(r["gross_proceeds"] - LOT for r in rows)
    proportional = sum(r["proportional_drag"] for r in rows)
    fixed = sum(r["fixed_drag"] for r in rows)
    expect(gross - proportional - fixed == totals["net"], "Cost reconciliation failed.")
    expect(all(a["exit_date"] < b["entry_date"] for a, b in zip(rows, rows[1:])), "Overlapping lots.")
    return {
        **totals, "ending": daily[-1]["settled"], "gross": gross, "cost": proportional + fixed,
        "proportional_drag": proportional, "fixed_drag": fixed,
        "below_min_buys": sum(r["buy_below_reference"] for r in rows),
        "below_min_sales": sum(r["sale_below_reference"] for r in rows),
        "net_breach": sum(r["loss_beyond_15_percent"] for r in rows),
        "missing_exits": sum(d["entry"] for d in daily) - len(rows),
        "denied": sum(d["denied"] for d in daily),
        "skipped_while_held": sum(d["skipped_while_held"] for d in daily),
        "cross_year": sum(r["crosses_year"] for r in rows),
        "exits": {kind: sum(r["reason"] == kind for r in rows) for kind in ("cross", "gap", "stop", "end")},
    }


def verify_original(data, bars, signal):
    trades = records(data["Trades.csv"])
    ledger = records(data["Daily.csv"])
    windows = json.loads(data["Summary.json"])["windows"]
    n_daily = n_sales = n_fields = 0
    for window in windows:
        year, case, rule = (window[k] for k in ("year", "case", "rule"))
        subset = [b for b in bars if b.day.year == year]
        rows, daily = simulate(subset, signal, *CASES[case], hold=rule == "hold")
        def prior(source):
            return [r for r in source if (r["year"], r["case"], r["rule"]) == (str(year), case, rule)]
        for subset_name, calculated, reference in (("trades", rows, prior(trades)), ("daily", daily, prior(ledger))):
            expect(len(calculated) == len(reference), f"{case} {rule} {year} {subset_name} length mismatch")
            for new, saved in zip(calculated, reference):
                for key, value in saved.items():
                    if key not in ("case", "rule", "year"):
                        expect(str(new[key]) == value, f"Prior {subset_name} mismatch {case} {rule} {year} {key}")
        totals = aggregate(rows, daily)
        for key in totals.keys() & window.keys():
            expect(window[key] == totals[key], f"Prior totals mismatch {year} {case} {rule} {key}")
            n_fields += 1
        n_daily += len(daily)
        n_sales += len(rows)
    expect((n_daily, n_sales, len(windows)) == (4260, 30, 12), "PIP-153 coverage mismatch")
    return {"daily": n_daily, "sales": n_sales, "summary_fields": n_fields, "windows": len(windows)}


def calculate():
    hashes, data = inputs()
    bars = candles(records(data["Prices.csv"]))
    signal = signals(bars)
    bars = [b for b in bars if b.day >= FIRST]
    expect(len(bars) == len(signal) == 1065, "Signal coverage mismatch")
    original = verify_original(data, bars, signal)
    all_sales, results = [], {}
    schedules = {"sma": set(), "hold": set()}
    for case, (bp, fixed) in CASES.items():
        report = {"bp_per_side": bp, "fixed_per_side": fixed}
        for rule in ("sma", "hold"):
            rows, daily = simulate(bars, signal, bp, fixed, hold=rule == "hold")
            totals = aggregate(rows, daily)
            schedules[rule].add(tuple((r["entry_date"], r["exit_date"], r["reason"]) for r in rows))
            if rule == "sma":
                totals["sales_short_of_100"] = max(0, 100 - len(rows))
                totals["by_exit_year"] = {
                    str(y): concentration([r for r in rows if r["exit_date"].startswith(str(y))])
                    for y in (2024, 2025, 2026)}
                expect(sum(q["net"] for q in totals["by_exit_year"].values()) == totals["net"], "Year mismatch")
            else:
                for key in ("best_gain", "best_entry", "best_exit", "best_percent_of_positive", "net_without_best"):
                    totals.pop(key)
            report[rule] = totals
            all_sales.extend({"case": case, "rule": rule, **r} for r in rows)
        report["sma_minus_hold"] = report["sma"]["net"] - report["hold"]["net"]
        report["sma_without_best_minus_hold"] = report["sma"]["net_without_best"] - report["hold"]["net"]
        results[case] = report
    paths = {rule: len(unique) for rule, unique in schedules.items()}
    summary = {
        "unit": "microdollars", "actual_orders": 0, "principal": LOT, "initial": START,
        "days": len(bars), "missing_days": 0, "overlaps": 0,
        "signal_counts": dict(Counter(signal.values())), "distinct_schedules": paths,
        "prior_annual_reconstruction": original, "cases": results}
    return summary, all_sales, hashes


def self_test():
    checks = []

    def check(label, passes):
        expect(passes, label)
        checks.append(label)

    def bar(offset, opening=100, low=95, close=100):
        return Bar(FIRST + timedelta(days=offset), F(opening), F(max(opening, close)), F(low), F(close))

    def fixture(days, sides):
        return simulate(days, {day.day: side for day, side in zip(days, sides)}, 20, 3100)

    check("Budget equality", budget_ok(6_262_000, 3100))
    check("Budget one microdollar short", not budget_ok(6_261_999, 3100))
    check("Reserve both fixed charges", not budget_ok(6_231_000, 3100))
    check("Absolute all-in cap", not budget_ok(100_000_000, 100_001))
    check("Stationary price expense plus flooring", proceeds(F(100), F(100), 20, 3100)["net"] == -8678)
    check("Uncharged unchanged price", proceeds(F(100), F(100), 0, 0)["net"] == 0)
    check("Both proportional charges before floor", proceeds(F(100), F(85), 20, 3100)["net"] == -101306)
    check("Stress stop expense", proceeds(F(100), F(85), 50, 6200)["net"] == -110657)
    rows, _ = fixture([bar(0, low=85)], ["up"])
    check("Entry day touch beats forced sale", rows[0]["reason"] == "stop" and rows[0]["net"] == -101306)
    rows, _ = fixture([bar(0), bar(1, 84, 80)], ["up", "down"])
    check("Gap precedes cross at worse open", rows[0]["reason"] == "gap" and rows[0]["gross_proceeds"] == 520800)
    rows, _ = fixture([bar(0), bar(1, 85, 80)], ["up", "down"])
    check("Stop equality precedes cross", rows[0]["reason"] == "stop")
    rows, _ = fixture([bar(0), bar(1, 90, 80)], ["up", "down"])
    check("Opening cross before intraday stop", rows[0]["reason"] == "cross" and rows[0]["gross_proceeds"] == 558000)
    rows, ledger = fixture([bar(0), bar(1, 80, 80), bar(2)], ["up", "up", "flat"])
    check("No reentry or delayed replacement", len(rows) == 1 and ledger[1]["skipped_while_held"] == 1)
    rows, _ = fixture([bar(0), bar(1, close=110)], ["up", "flat"])
    check("Only final close forced", rows[0]["reason"] == "end" and rows[0]["gross_proceeds"] == 682000)
    baseline = [bar(k) for k in range(53)]
    base = signals(baseline)
    baseline[50] = bar(50, close=120)
    moved = signals(baseline)
    check("Last completed close, equality to rise", base[FIRST+timedelta(days=51)] == "flat" and
          moved[FIRST+timedelta(days=51)] == "up")
    before = moved[FIRST+timedelta(days=51)]
    baseline[51] = bar(51, low=50, close=50)
    changed = signals(baseline)
    check("No current-close lookahead", changed[FIRST+timedelta(days=51)] == before and
          changed[FIRST+timedelta(days=52)] == "down")
    tied = [{"entry_date": str(k), "exit_date": str(k), "net": net} for k, net in enumerate((10, 10, -9, 0))]
    reduced = concentration(tied)
    check("Drop one earliest tied winner", reduced["net_without_best"] == 1 and reduced["best_entry"] == "0"
          and reduced["best_percent_of_positive"] == 50)
    check("Zero or loss stays intact", concentration(tied[2:])["net_without_best"] == -9)
    check("No wins, undefined concentration", concentration([])["best_percent_of_positive"] is None)
    sample = {"date": "2023-11-01", "open": "2", "high": "3", "low": "1", "close": "2"}
    for label, test_rows, cause in (
            ("Missing first candle", [{**sample, "date": "2023-11-02"}], "Unpriced"),
            ("Duplicate candle", [sample, sample], "Unpriced"),
            ("Invalid OHLC", [{**sample, "low": "2.1"}], "Invalid"),
            ("Zero price", [{**sample, "low": "0"}], "Invalid"),
            ("Missing terminal candles", [sample], "Incomplete")):
        try:
            candles(test_rows)
        except ValueError as e:
            check(label, str(e).startswith(cause))
        else:
            raise ValueError(label + " not rejected")
    return checks


def as_json(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def as_csv(rows):
    stream = io.StringIO(newline="")
    output = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    output.writeheader()
    output.writerows(rows)
    return stream.getvalue().encode()


def retain(name, content, write):
    path = HERE / name
    if write and not path.exists():
        with path.open("xb") as f:
            f.write(content)
    expect(path.read_bytes() == content, f"{name} changed. Keep the original and investigate.")


def compare(sales):
    others = {name: (HERE.parent / "common_clock" / name).read_bytes() for name in ("Trades.csv", "Daily.csv")}
    other_sales, other_days = records(others["Trades.csv"]), records(others["Daily.csv"])
    fields = {
        "entry_date": "entry_date", "exit_date": "exit_date", "reason": "reason", "net": "net",
        "gross_sale": "gross_proceeds", "after_rate": "proceeds_before_fixed", "fixed_both": "fixed_drag",
        "balance_before": "settled_before", "balance_after": "settled_after",
        "below_min_buy": "buy_below_reference", "below_min_sale": "sale_below_reference",
        "net_breach": "loss_beyond_15_percent",
    }
    _, data = inputs()
    bars = candles(records(data["Prices.csv"]))
    signal = signals(bars)
    n_trades = n_days = 0
    daily_fields = ["date", "signal", "entry", "exit", "equity", "settled", "denied"]
    for case in ("standard", "stress"):
        for rule in ("sma", "hold"):
            def selected(rows):
                return [r for r in rows if (r["case"], r["rule"]) == (case, rule)]
            mine, theirs = selected(sales), selected(other_sales)
            expect(len(mine) == len(theirs), "Sale count mismatch")
            for own, other in zip(mine, theirs):
                for k, v in fields.items():
                    expect(other[k] == str(own[v]), "Sale field mismatch " + k)
                n_trades += 1
            _, daily = simulate([b for b in bars if b.day >= FIRST], signal, *CASES[case], hold=rule == "hold")
            other_period = selected(other_days)
            expect(len(daily) == len(other_period), "Day count mismatch")
            for day, other in zip(daily, other_period):
                for key in daily_fields:
                    expect(str(day[key]) == other[key], "Day field mismatch " + key)
                n_days += 1
    expect(len(other_sales) == n_trades and len(other_days) == n_days, "Extra rows in continuous ledger")
    return {"source": "common_clock", "sales": n_trades, "daily": n_days, "sale_fields": fields,
            "day_fields": daily_fields, "hashes": {name: digest(raw) for name, raw in others.items()}}


if __name__ == "__main__":
    expect(sys.version_info[:2] == (3, 12), "Requires Python 3.12")
    expect(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode, "Run with -I -S -B")
    expect(len(sys.argv) == 2 and sys.argv[1] in ("write", "check", "test"), "Use write, check or test")
    checks = self_test()
    print(f"{len(checks)} synthetic checks passed.")
    if sys.argv[1] == "test":
        sys.exit(0)
    write = sys.argv[1] == "write"
    summary, trades, hashes = calculate()
    verification = compare(trades)
    files = {"Costs.json": as_json(summary), "Trades.csv": as_csv(trades), "Comparison.json": as_json(verification)}
    for name, raw in files.items():
        retain(name, raw, write)
    receipt = {
        "run": "PIP-161", "python": sys.version.split()[0], "PIP-153": hashes,
        "protocol_sha256": PINNED_FREEZE, "costs.py": digest(Path(__file__).read_bytes()),
        "files": {name: digest(raw) for name, raw in files.items()}, "synthetic_checks": checks}
    retain("Receipt.json", as_json(receipt), write)
    print("Verified reference and continuous ledgers.", verification["sales"], "sales,", verification["daily"], "days.")
    for case, report in summary["cases"].items():
        print(case, *[report["sma"][key] for key in ("net", "cost", "best_gain", "net_without_best")],
              report["hold"]["net"])
