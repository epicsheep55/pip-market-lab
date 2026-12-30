"""PIP-167. Compare recorded account marks one exact hour after a fixed signal."""
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import io
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "beebots" / "beebots-30-days-hourly.csv"
PIN = "c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308"
PLAN_PIN = "af8f367031fe0dba7d23a5b0aa0326a235cd237623ab5fd86e17f581de4ffd2f"
START = datetime(2026, 9, 25, 17, tzinfo=timezone.utc)
HOURS = 720
NOMINAL = {"breezy": 33300, "bizzy": 33300, "boozy": 33300, "total": 99900}
RULES = ("fixed_1", "fixed_2", "fixed_5", "trail_1")
AI_CENTS = 4235


def stamp(hour):
    return None if hour is None else (START + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:00Z")


def read_source():
    data = SOURCE.read_bytes()
    if sha256(data).hexdigest() != PIN or sha256((HERE / "Plan.md").read_bytes()).hexdigest() != PLAN_PIN:
        raise ValueError("Source or scope differs from the frozen test")
    rows = csv.reader(io.StringIO(data.decode("utf-8")), strict=True)
    if next(rows) != ["hour_utc", *(name + "_usd" for name in NOMINAL)]:
        raise ValueError("Unexpected schema")
    series = {name: [None] * (HOURS + 1) for name in NOMINAL}
    previous, gaps = -1, []
    for row in rows:
        date = datetime.strptime(row[0], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        h = (date - START) // timedelta(hours=1)
        if row[0] != stamp(h) or not previous < h <= HOURS:
            raise ValueError("Nonhourly, duplicate, unusual or reversed time")
        if previous + 1 < h:
            gaps.append(dict(last=stamp(previous), first=stamp(h), missing=h - previous - 1))
        for key, amount in zip(NOMINAL, row[1:], strict=True):
            if re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", amount) is None:
                raise ValueError("Invalid cents")
            series[key][h] = int(Decimal(amount) * 100)
        previous = h
    if (previous != HOURS or series["total"][0] is None
            or [gap["missing"] for gap in gaps] != [14, 75]):
        raise ValueError("Incomplete endpoints or coverage changed")
    return series, gaps


def history(marks, capital, rule, strict):
    """Read each scheduled hour once. A missing +1 mark always stops the path."""
    if rule not in RULES or not marks:
        raise ValueError("Unexpected policy or no data")
    result = dict(state="unknown", trigger_hour=None, trigger_cents=None,
                  next_hour=None, mark_cents=None, missing_before=0, high_cents=None)
    high = None
    for hour, value in enumerate(marks):
        if value is None:
            result["missing_before"] += 1
            if strict:
                return dict(result, state="history_gap", first_missing_hour=hour)
            continue
        high = max(high, value) if high is not None else value
        result["high_cents"] = high
        if rule == "trail_1":
            trigger = 100 * high >= 101 * capital and 100 * value <= 99 * high
        else:
            trigger = 100 * value >= (100 + int(rule[-1])) * capital
        if trigger:
            later = hour + 1
            result.update(trigger_hour=hour, trigger_cents=value, next_hour=later)
            if later >= len(marks) or marks[later] is None:
                return dict(result, state="missing_next")
            return dict(result, state="next_mark", mark_cents=marks[later])
    if marks[-1] is None:
        return dict(result, state="missing_terminal")
    return dict(result, state="continued", mark_cents=marks[-1])


def amount(cents):
    """Display USD to cents with ties rounded away from zero, only at output."""
    if cents is None:
        return None
    rounded = int(abs(Fraction(cents)) + Fraction(1, 2))
    sign = "-" if cents < 0 and rounded else ""
    return f"{sign}{rounded // 100}.{rounded % 100:02d}"


def summarize(parts, accounts):
    """Evaluate one combined decision or the sum of independent sleeve decisions."""
    if len(parts) != len(accounts) or not accounts:
        raise ValueError("Inconsistent books")
    start = sum(NOMINAL[key] for key in accounts)
    if any(out["mark_cents"] is None for out in parts):
        return None
    gross = sum(out["mark_cents"] for out in parts)
    bills = [Fraction(AI_CENTS, 1 if key == "total" else 3) for key in accounts]
    elapsed = [out["next_hour"] if out["state"] == "next_mark" else HOURS for out in parts]
    fees = {"zero": Fraction(), "uniform": sum(fee * hours / HOURS
                                                for fee, hours in zip(bills, elapsed, strict=True)),
            "full": sum(bills)}
    decisions = sum(out["state"] == "next_mark" for out in parts)
    costs = {}
    for scenario, expense in fees.items():
        margin = gross - start - expense
        costs[scenario] = dict(
            bill_cents_exact=str(expense), bill=amount(expense), balance=amount(gross - expense),
            change=amount(margin), change_cents_exact=str(margin),
            positive=margin > 0, change_extra_1=amount(margin - 100 * decisions),
            change_extra_5=amount(margin - 500 * decisions))
    return dict(mark_cents=gross, opening_cents=start, decisions=decisions, costs=costs)


def analyze():
    data, gaps = read_source()
    accounts = {}
    paths = {}
    for key, marks in data.items():
        high = max(price for price in marks if price is not None)
        accounts[key] = dict(initial_cents=NOMINAL[key], first_cents=marks[0], last_cents=marks[-1],
                             peak_cents=high, first_peak=stamp(marks.index(high)),
                             peak_less_full_bill_gain=amount(high - NOMINAL[key] - Fraction(
                                 AI_CENTS, 1 if key == "total" else 3)),
                             continued_less_full_bill_gain=amount(marks[-1] - NOMINAL[key] - Fraction(
                                 AI_CENTS, 1 if key == "total" else 3)))
    for label, strict in (("continuous", True), ("observed_only", False)):
        rows = {}
        for rule in RULES:
            series = {name: history(data[name], principal, rule, strict)
                      for name, principal in NOMINAL.items()}
            for key, outcome in series.items():
                summary = summarize([outcome], [key])
                if summary:
                    summary["change_vs_continuing"] = amount(outcome["mark_cents"] - data[key][-1])
                    standard_bill = Fraction(AI_CENTS, 1 if key == "total" else 3)
                    used = Fraction(summary["costs"]["uniform"]["bill_cents_exact"])
                    summary["uniform_vs_continuing"] = amount(
                        outcome["mark_cents"] - data[key][-1] + standard_bill - used)
                outcome.update(trigger_utc=stamp(outcome["trigger_hour"]),
                               next_utc=stamp(outcome["next_hour"]), summary=summary)
            sleeves = list(NOMINAL)[:3]
            rows[rule] = dict(accounts=series, independent_sleeves=summarize(
                [series[key] for key in sleeves], sleeves))
        paths[label] = rows
    return dict(source_sha256=PIN, plan_sha256=PLAN_PIN, start=stamp(0), end=stamp(HOURS),
                scheduled=HOURS + 1, observed=sum(value is not None for value in data["total"]),
                gaps=gaps, accounts=accounts, paths=paths,
                scope="Published account marks only. No authenticated closing sale or payment.")
