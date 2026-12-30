"""Independent Wednesday schedule and source-bill maturities. No market IDs emitted."""

from copy import deepcopy
from datetime import date, datetime, timedelta
from fractions import Fraction
import re


WEEK = timedelta(days=7)
STARTS = tuple(date.fromisoformat("2026-" + part) for part in
               ("02-18", "03-25", "04-29", "06-03", "07-08", "08-12",
                "09-16", "10-21", "11-25"))


def _day(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value or day.weekday() >= 5:
        raise ValueError("invalid rate date")
    return day


def _valid(fields):
    if not fields:
        return False
    quoted = [fields.get(f"ROUND_B1_{kind}_4WK_2") for kind in ("CLOSE", "YIELD")]
    if not all(isinstance(x, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", x)
               for x in quoted):
        return False
    b, y = (100 * Fraction(x) for x in quoted)
    if min(b, y) <= 0 or b.denominator != 1 or y.denominator != 1:
        return False
    # Test the yield in annual basis points using integer cross multiplication.
    price = 3_600_000 - 28 * b
    return price > 0 and abs(3_650_000 * b - y * price) <= 3 * price


def _calendar(facts):
    if facts["datekey"] != "QUOTE_DATE":
        raise ValueError("wrong date basis")
    days = set(map(_day, facts["calendar"]))
    if len(days) != len(facts["calendar"]):
        raise ValueError("duplicate published date")
    lookup = {}
    for row in facts["observations"]:
        q = _day(row["day"])
        if q in lookup:
            raise ValueError("duplicate observation")
        lookup[q] = row["fields"]
    schedule = []
    release = None
    for s in STARTS:
        e, a, b = s + 4 * WEEK, s - WEEK, s - 4 * WEEK
        assert s.weekday() == 2 and (release is None or s - release == WEEK)
        assert b < a < s < e
        ready = {s, e, a, b} <= days and all(_valid(lookup.get(q)) for q in (a, b))
        schedule.append(dict(start=s.isoformat(), maturity=e.isoformat(),
                             lag_7_date=a.isoformat(), lag_28_date=b.isoformat(),
                             available=ready))
        release = e
    return schedule, lookup


def _record(seen, identifier, maturity):
    if not isinstance(identifier, str) or not re.fullmatch("[A-Z0-9]{9}", identifier):
        raise ValueError("unsupported security identifier")
    if seen.setdefault(identifier, maturity) != maturity:
        raise ValueError("conflicting issue maturity")


def exposure(facts):
    schedule, lookup = _calendar(facts)
    out, all_ids = {}, {}
    for lag in ("lag_7", "lag_28"):
        ids = {}
        group = dict.fromkeys(("before_open", "on_open", "between", "on_end", "after_end"), 0)
        for row in schedule:
            if not row["available"]:
                continue
            q = _day(row[lag + "_date"])
            fields = lookup[q]
            stamp = fields.get("MATURITY_DATE_4WK")
            ident = fields.get("CUSIP_4WK")
            if not stamp or not ident:
                continue
            actual = datetime.strptime(stamp, "%Y-%m-%dT00:00:00").date()
            if actual <= q:
                raise ValueError("maturity not after quote")
            _record(ids, ident, actual)
            _record(all_ids, ident, actual)
            start, end = _day(row["start"]), _day(row["maturity"])
            bucket = ("before_open" if actual < start else "on_open" if actual == start
                      else "between" if actual < end else "on_end" if actual == end
                      else "after_end")
            group[bucket] += 1
        n = sum(group.values())
        due = group["before_open"] + group["on_open"]
        out[lag] = dict(group, matched=n, missing=len(schedule) - n, due_by_open=due,
                        before_end=due + group["between"], unique_ids=len(ids))
    out["unique_ids"] = len(all_ids)
    return out


def check(result, facts):
    schedule, lookup = _calendar(facts)
    assert result["schedule"] == schedule
    assert all(type(r["available"]) is bool for r in result["schedule"])
    assert len(schedule) == 9 and all(row["available"] for row in schedule)
    assert len(lookup) == 18
    # Availability stress only. The printed dates do not certify publication.
    for lag, expected in (("lag_7_date", [9, 0, 0]), ("lag_28_date", [9, 9, 9])):
        assert [sum(_day(r[lag]) + timedelta(days=d) < _day(r["start"]) for r in schedule)
                for d in (6, 7, 8)] == expected
    for left, right in zip(schedule, schedule[1:]):
        assert left["maturity"] == right["lag_7_date"] < right["start"]
    # The first maturity is also the following 7-day quote date. One missing
    # record must disable both pairs without moving either decision.
    gap = deepcopy(facts)
    gap["calendar"].remove(schedule[0]["maturity"])
    assert [r["available"] for r in _calendar(gap)[0]] == [False, False] + [True] * 7
    for lag in ("lag_7_date", "lag_28_date"):
        changed = deepcopy(facts)
        row = next(x for x in changed["observations"] if x["day"] == schedule[0][lag])
        row["fields"]["ROUND_B1_CLOSE_4WK_2"] = None
        assert [r["available"] for r in _calendar(changed)[0]] == [False] + [True] * 8
    changed = deepcopy(facts)
    for quote in changed["observations"]:
        if quote["day"] == schedule[0]["lag_7_date"]:
            quote["day"] = schedule[0]["start"]
    assert not _calendar(changed)[0][0]["available"]
    for field in ("calendar", "observations"):
        changed = deepcopy(facts)
        changed[field].append(changed[field][0])
        try:
            _calendar(changed)
        except ValueError:
            continue
        raise AssertionError("duplicate date admitted")
    # An additional observation of the same fictional issue adds no new claim.
    repeated = {}
    for _ in range(2):
        _record(repeated, "EXAMPLE00", STARTS[0])
    assert len(repeated) == 1
    details = exposure(facts)
    assert details["lag_7"]["between"] == 9 and details["lag_28"]["before_open"] == 9
    assert details["unique_ids"] == 18
    return len(schedule)
