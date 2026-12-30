"""Independent calendar-indexed reconstruction of published account marks."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import sqlite3

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "beebots" / "beebots-30-days-hourly.csv"
SHA = "c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308"
START = datetime(2026, 9, 25, 17, tzinfo=timezone.utc)
END = 720
HOUR = timedelta(hours=1)
ACCOUNTS = {"Breezy": 33_300, "Bizzy": 33_300, "Boozy": 33_300, "Total": 99_900}
RULES = {101: "plus_1", 102: "plus_2", 105: "plus_5", 0: "trail_1"}


def utc(tick):
    return (START + HOUR * tick).strftime("%Y-%m-%dT%H:%MZ") if tick is not None else None


def cents(s):
    value = Fraction(s) * 100
    if value.denominator != 1 or value < 0:
        raise ValueError("Invalid integer-cent mark")
    return int(value)


def read_source():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Source changed")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    if next(reader) != ["hour_utc", *(name.lower() + "_usd" for name in ACCOUNTS)]:
        raise ValueError("Column mismatch")
    rows = {}
    previous = -1
    for line in reader:
        if len(line) != 5:
            raise ValueError("Unexpected row width")
        dt = datetime.strptime(line[0], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        tick, remainder = divmod(dt - START, HOUR)
        if remainder or tick <= previous or tick > END or utc(tick) != line[0]:
            raise ValueError("Invalid chronological sequence")
        rows[tick] = dict(zip(ACCOUNTS, map(cents, line[1:]), strict=True))
        previous = tick
    gaps = [(a, b) for a, b in zip(rows, list(rows)[1:]) if b > a + 1]
    if len(rows) != 632 or 0 not in rows or END not in rows or [b-a-1 for a,b in gaps] != [14,75]:
        raise ValueError("Calendar differs from the published coverage")
    return rows, gaps


FIRST = """
WITH daily AS (
    SELECT h, amount,
           MAX(amount) OVER (ORDER BY h ROWS UNBOUNDED PRECEDING) AS peak,
           h + 1 - ROW_NUMBER() OVER (ORDER BY h) AS earlier_missing
    FROM marks
),
rules(rule) AS (VALUES (101),(102),(105),(0)),
signal AS (
    SELECT rule, MIN(h) AS first_tick FROM daily CROSS JOIN rules
    WHERE (rule > 0 AND 100 * amount >= :principal * rule)
       OR (rule = 0 AND 100 * peak >= :principal * 101 AND 100 * amount <= 99 * peak)
    GROUP BY rule
)
SELECT r.rule, d.h, d.amount, d.peak, d.earlier_missing, n.amount AS later
FROM rules r
LEFT JOIN signal s ON r.rule = s.rule
LEFT JOIN daily d ON d.h = s.first_tick
LEFT JOIN marks n ON n.h = d.h + 1
ORDER BY r.rule
"""


def select(series, principal):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("CREATE TABLE marks (h INTEGER PRIMARY KEY, amount INTEGER NOT NULL) STRICT")
        db.executemany("INSERT INTO marks VALUES (?, ?)", series.items())
        return {row[0]: row[1:] for row in db.execute(FIRST, {"principal": principal})}
    finally:
        db.close()


def observation(trigger, series, horizon, gap, strict):
    tick, mark, high, missed, following = trigger
    censor = None
    if strict and gap is not None and (tick is None or gap < tick):
        tick = mark = high = following = None
        missed = 0
        censor = gap
    target = None if tick is None else tick + 1
    if censor is not None:
        state, outcome, value = "censored_gap", None, None
    elif tick is not None and following is None:
        state, outcome, value = "missing_next", None, None
        censor = target
    elif tick is not None:
        state, outcome, value = "next_hour_mark", target, following
    elif 0 in series and horizon in series:
        state, outcome, value = "continued_bot", horizon, series[horizon]
    else:
        state, outcome, value = "missing_endpoint", None, None
    return dict(status=state, trigger_utc=utc(tick), trigger_cents=mark, peak_at_trigger_cents=high,
                prior_missing_hours=missed, required_utc=utc(target), censored_utc=utc(censor),
                endpoint_utc=utc(outcome), endpoint_hour=outcome, endpoint_cents=value)


def bill(item, principal, full, terminal):
    amount = item["endpoint_cents"]
    if amount is None:
        return None
    movement = amount - principal
    elapsed = item["endpoint_hour"]
    return dict(optimistic_gain_cents=movement, versus_end_cents=amount-terminal,
                full_bill_gain_cents=str(movement-full),
                linear_bill_gain_cents=str(movement-full*elapsed/END))


def high(series):
    tick = max(sorted(series), key=series.get)
    return {"utc": utc(tick), "cents": series[tick]}


def synthetic():
    # Golden examples (hours numbered from 0 and values in cents).
    examples = [
        ("exact_edge", [10000,10100,9980], 101, False, "next_hour_mark", 1, 9980),
        ("below_edge", [10000,10099,9980], 101, True, "continued_bot", None, 9980),
        ("recovered_after_gap", [10000,10100,None,11100], 101, False, "missing_next", 1, None),
        ("gap_at_execution", [10000,10100,None,11100], 101, True, "missing_next", 1, None),
        ("gap_before_signal", [10000,None,10200,10001], 102, False, "next_hour_mark", 2, 10001),
        ("strict_gap", [10000,None,10200,10001], 102, True, "censored_gap", None, None),
        ("hold_descriptive", [10000,None,10001], 105, False, "continued_bot", None, 10001),
        ("hold_strict", [10000,None,10001], 105, True, "censored_gap", None, None),
        ("last_trigger", [10000,10500], 105, True, "missing_next", 1, None),
        ("unarmed", [10000,10099,9900], 0, False, "continued_bot", None, 9900),
        ("higher_trail", [10000,10100,11000,10891,10890,10800], 0, True, "next_hour_mark", 4, 10800),
        ("exact_trail", [10000,10100,9999,9980], 0, True, "next_hour_mark", 2, 9980),
        ("no_endpoint", [10000,9999,None], 101, False, "missing_endpoint", None, None),
        ("first_only", [10000,10100,9800,10500,10800], 101, True, "next_hour_mark", 1, 9800),
        ("gap_after_exit", [10000,10100,9800,None,10800], 101, True, "next_hour_mark", 1, 9800),
    ]
    for name, marks, rule, strict, state, tick, expected in examples:
        series = {i: price for i, price in enumerate(marks) if price is not None}
        gap = next((i for i,p in enumerate(marks) if p is None), None)
        result = observation(select(series, 10000)[rule], series, len(marks)-1, gap, strict)
        if (state, utc(tick), expected) != (result["status"], result["trigger_utc"], result["endpoint_cents"]):
            raise ValueError((name, result))
    return [row[0] for row in examples]


def process():
    controls = synthetic()
    rows, gaps = read_source()
    first_gap = gaps[0][0] + 1
    outputs = {}
    for name, principal in ACCOUNTS.items():
        marks = {h: row[name] for h, row in rows.items()}
        charge = Fraction(4235, 1 if name == "Total" else 3)
        signals = select(marks, principal)
        results = {}
        for rule, label in RULES.items():
            results[label] = {}
            for strict, lens in [(True,"primary"), (False,"secondary")]:
                item = observation(signals[rule], marks, END, first_gap, strict)
                item["comparison"] = bill(item, principal, charge, marks[END])
                results[label][lens] = item
        outputs[name] = dict(principal_cents=principal, first_cents=marks[0], final_cents=marks[END],
                             peak=high(marks), initial_continuous_peak=high({k:v for k,v in marks.items() if k < first_gap}),
                             full_ai_cents=str(charge), rules=results)
    peak = outputs["Total"]["peak"]["cents"]
    return dict(observations=len(rows), scheduled_hours=END+1, total_missing_hours=END+1-len(rows),
                gaps=[dict(previous=utc(a), following=utc(b), missing_hours=b-a-1) for a,b in gaps],
                first_missing_utc=utc(first_gap), controls=controls, accounts=outputs,
                total_high_less_bill_cents=peak-4235, total_best_gain_after_bill_cents=peak-4235-99900,
                digests={path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in [SOURCE, HERE/"Scope.md", HERE/"Two-lenses.md", Path(__file__)]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    outcome = process()
    report = HERE / "Independent.json"
    serialized = json.dumps(outcome, sort_keys=True, indent=2) + "\n"
    if args.record:
        with report.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
    if report.read_text(encoding="utf-8") != serialized:
        raise SystemExit("Mismatch against the independent receipt")
    for account, details in outcome["accounts"].items():
        print(account, details["peak"], "terminal", details["final_cents"])
        for key, record in details["rules"].items():
            secondary = record["secondary"]
            print(key, record["primary"]["status"], secondary["trigger_utc"],
                  secondary["trigger_cents"], secondary["endpoint_cents"], secondary["prior_missing_hours"])
    print(outcome["gaps"], "peak minus full bill", outcome["total_high_less_bill_cents"])
