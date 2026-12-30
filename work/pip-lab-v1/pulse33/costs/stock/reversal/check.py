"""Validate the retained calendar and return indices only. No file or network I/O."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
import re


SLOTS = {"entry": "17:38", "exit": "17:53"}
NANO = 1_000_000_000


def _sessions():
    days = []
    for n in range(33):
        d = date(2026, 11, 27) + timedelta(days=n)
        if d.weekday() < 5 and d != date(2026, 12, 25):
            short = d in (date(2026, 11, 27), date(2026, 12, 24))
            days.append(dict(date=d.isoformat(), open="09:30", close="13:00" if short else "16:00"))
    return days


def _instant(timestamp, day, slot):
    # The entire permitted interval is in one UTC minute. Preserve all 9 digits.
    if not isinstance(timestamp, str):
        return None
    m = re.fullmatch(day + "T" + SLOTS[slot] + r":([0-5][0-9])(?:\.([0-9]{1,9}))?(?:Z|\+00:00)", timestamp)
    if not m:
        return None
    value = int(m[1]) * NANO + int((m[2] or "").ljust(9, "0"))
    return value if 5 * NANO <= value <= 10 * NANO else None


def _selected(row):
    data = row.get("data")
    if row.get("status") != "present" or type(data) is not list or not 1 <= len(data) <= 2:
        return None
    last = 10 * NANO + 1
    for quote in data:
        if type(quote) is not dict:
            return None
        ns = _instant(quote.get("t"), row["day"], row["slot"])
        if ns is None or ns >= last:
            return None
        last = ns
    q = data[0]
    if q.get("c") != ["R"] or q.get("z") != "C":
        return None
    if not all(type(q.get(k)) is str and q[k].strip() for k in ("ax", "bx")):
        return None
    if not all(type(q.get(k)) is int and q[k] > 0 for k in ("as", "bs")):
        return None
    for price in (q.get("ap"), q.get("bp")):
        if type(price) is not int and not (type(price) is Decimal and price.is_finite()):
            return None
        if price <= 0:
            return None
    ask, bid = Fraction(q["ap"]), Fraction(q["bp"])
    if not 0 < 20_000 * (ask - bid) <= 25 * (ask + bid):
        return None
    return ask, q["as"] if row["slot"] == "entry" else q["bs"]


def locked_count(rows):
    """Count positive locked prices on the newest record only."""
    count = 0
    for row in rows:
        if row.get("status") == "present" and row.get("data"):
            q = row["data"][0]
            for p in (q.get("ap"), q.get("bp")):
                if type(p) is not int and not (type(p) is Decimal and p.is_finite()):
                    break
            else:
                count += int(q["ap"] == q["bp"] > 0)
    return count


def coverage(calendar, rows):
    """Return eligible (day, entry index, exit index) tuples in calendar order."""
    if calendar.get("sessions") != _sessions() or calendar.get("time_zone") != "America/New_York":
        raise ValueError("calendar mismatch")
    days = [r["date"] for r in calendar["sessions"] if r["close"] == "16:00"]
    found = {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("day") not in days or row.get("slot") not in tuple(SLOTS):
            raise ValueError("outside fixed membership")
        key = row["day"], row["slot"]
        if key in found:
            raise ValueError("duplicate slot")
        found[key] = i, _selected(row)
    eligible = []
    for day in days:
        i, buy = found.get((day, "entry"), (None, None))
        j, sell = found.get((day, "exit"), (None, None))
        if buy and sell and min(buy[1], sell[1]) * buy[0] >= 1:
            eligible.append((day, i, j))
    return eligible


def tests():
    """Only invented quotes, including the exact spread and nanosecond limits."""
    calendar = dict(sessions=_sessions(), time_zone="America/New_York")
    day = "2026-11-30"

    def slot(kind, *seconds, **change):
        ticks = [dict(ap=801, bp=799, ax="Y", bx="X", t=day + "T" + SLOTS[kind] + ":" + s + "Z",
                      z="C", c=["R"], **{"as": 1, "bs": 1}) for s in seconds]
        if ticks:
            ticks[0].update(change)
        return dict(day=day, slot=kind, status="present", data=ticks)

    def entry(**change):
        return slot("entry", "10.000000000", "09.999999999", **change)

    sale = slot("exit", "05.000000000")
    expected = [(day, 1, 0)]
    assert coverage(calendar, [sale, entry()]) == expected  # spread exactly 25 bp
    assert coverage(calendar, [sale, entry(ap=1, bp=Decimal("0.999"))]) == expected
    locked = entry(ap=1, bp=1)
    assert coverage(calendar, [sale, locked]) == []
    assert locked_count([sale, locked]) == 1
    cheap = entry(ap=Decimal("0.5"), bp=Decimal("0.499"), **{"as": 2})
    enough = slot("exit", "06", bs=2)
    assert coverage(calendar, [enough, cheap]) == expected
    assert coverage(calendar, [sale, cheap]) == []
    short = entry(ap=Decimal("0.5"), bp=Decimal("0.499"))
    assert coverage(calendar, [enough, short]) == []

    # Each malformed newest quote has a valid older candidate. Never substitute it.
    bad = [entry(**override) for override in (
        {"ap": Decimal("801.00000000000000000001")}, {"bp": 802}, {"ap": 0},
        {"bp": -1}, {"ap": True}, {"bp": Decimal("NaN")}, {"ap": Decimal("Infinity")},
        {"as": 0}, {"bs": True}, {"as": Decimal("1")}, {"ax": " "}, {"bx": None},
        {"c": ["R", "R"]}, {"c": "R"}, {"c": []}, {"z": "A"},
        {"t": "2026-12-01T17:38:10Z"}, {"t": day + "T17:53:10Z"},
    )]
    bad.extend(slot("entry", *times) for times in (
        ("10.000000001", "10"), ("04.999999999",), ("10", "04.999999999"),
        ("09.2", "09.200000000"), ("09.000000001", "09.000000002"),
        ("10.0000000000",), ("10", "09", "08"), (),
    ))
    bad.extend([dict(entry(), status="missing"), dict(day=day, slot="entry", status="missing")])
    for x in bad:
        assert coverage(calendar, [sale, x]) == []
    assert coverage(calendar, [entry()]) == []
    assert coverage(calendar, [entry(), dict(sale, status="missing", data=[])]) == []
    rejected = [
        (calendar, [entry(), entry()]), (calendar, [dict(entry(), day="2026-12-24")]),
        (calendar, [dict(entry(), day="2026-11-27")]), (calendar, [dict(entry(), slot="other")]),
        (dict(calendar, sessions=_sessions()[1:]), []),
    ]
    for cal, rows in rejected:
        try:
            coverage(cal, rows)
        except ValueError:
            continue
        raise AssertionError("calendar or membership error accepted")
    return 9 + len(bad) + len(rejected)
