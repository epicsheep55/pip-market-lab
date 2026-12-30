"""Standalone expected results for invented normalized quotes. No collector dependency."""
from collections import Counter
from fractions import Fraction as F
import json
import re

STAMP = re.compile(r"2026-12-30T17:40:([0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")


def _ns(text):
    m = STAMP.fullmatch(text) if type(text) is str else None
    if m is None:
        return None
    n = int(m[1]) * 10**9 + int((m[2] or "").ljust(9, "0"))
    return n if 3_000_000_000 <= n <= 8_000_000_000 else None


def _price(x):
    return F(x) if type(x) is str and re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,20})?", x) else None


def _inspect(feed, rows):
    """These normalized fields describe controls only, independent of wire spelling."""
    if feed not in ("iex", "sip") or type(rows) is not list or len(rows) > 2:
        return "invalid"
    if not rows:
        return "missing"
    if not all(type(row) is dict for row in rows):
        return "invalid"
    times = [_ns(row.get("time")) for row in rows]
    if None in times:
        return "time"
    if len(times) == 2 and times[0] <= times[1]:
        return "tie" if times[0] == times[1] else "reversed"
    latest = rows[0]
    if latest.get("tape") != "C":
        return "tape"
    if latest.get("conditions") != ["R"]:
        return "condition"
    for side in ("bid", "ask"):
        venue = latest.get(side + "_venue")
        size = latest.get(side + "_size")
        price = _price(latest.get(side))
        if type(venue) is not str or not re.fullmatch("[A-Z]", venue) or (feed == "iex" and venue != "V"):
            return "venue"
        if type(size) is not int or size < 1:
            return "size"
        if price is None or price <= 0:
            return "price"
    bid, ask = F(latest["bid"]), F(latest["ask"])
    if bid >= ask:
        return "locked_or_crossed"
    return "eligible" if 20_000 * (ask - bid) <= 25 * (ask + bid) else "wide"


def check():
    base = dict(time="2026-12-30T17:40:08Z", tape="C", conditions=["R"],
                bid="99.99", ask="100.01", bid_size=1, ask_size=2, bid_venue="V", ask_venue="V")
    earlier = dict(base, time="2026-12-30T17:40:03Z")
    counts = Counter()

    def expect(feed, rows, expected):
        status = _inspect(feed, rows)
        assert status == expected, (status, expected)
        counts[status] += 1
        return status

    def at(local):
        return dict(base, time="2026-12-30T17:40:" + local)

    for feed in ("iex", "sip"):
        expect(feed, [earlier], "eligible")
        expect(feed, [base, earlier], "eligible")
        expect(feed, [at("07.000000002Z"), at("07.000000001Z")], "eligible")
        expect(feed, [at("07.000000001Z"), at("07.000000002Z")], "reversed")
        expect(feed, [base, at("08.000000000Z")], "tie")
        expect(feed, [at("07.1Z"), at("07.100000000+00:00")], "tie")
        expect(feed, [at("02.999999999Z")], "time")
        expect(feed, [at("08.000000001Z")], "time")
        expect(feed, [base, at("02.999999999Z")], "time")
        expect(feed, [at("07.1234567890Z")], "time")
        expect(feed, [at("07")], "time")
        expect(feed, [dict(base, time=None)], "time")
        for tape in ("A", "B", "V", "c", "", None):
            expect(feed, [dict(base, tape=tape), earlier], "tape")
        for conditions in ([], ["R", "X"], ["R", "R"], ["X"], None):
            expect(feed, [dict(base, conditions=conditions)], "condition")
        for side in ("bid", "ask"):
            for suffix, error in (("", "price"), ("_size", "size"), ("_venue", "venue")):
                key = side + suffix
                expect(feed, [{k: v for k, v in base.items() if k != key}, earlier], error)
                expect(feed, [base | {key: None}, earlier], error)
            for bad in ("0", "-1", "NaN", True, ""):
                expect(feed, [base | {side: bad}, earlier], "price")
            for bad in (0, -1, True, "1", 1.0):
                expect(feed, [base | {side + "_size": bad}, earlier], "size")
            for bad in ("vv", "v", "1", "Ｖ", "V "):
                expect(feed, [base | {side + "_venue": bad}, earlier], "venue")
            expect(feed, [base | {side + "_venue": "Q"}], "eligible" if feed == "sip" else "venue")
        expect(feed, [dict(base, bid="100.01")], "locked_or_crossed")
        expect(feed, [dict(base, bid="100.02")], "locked_or_crossed")
        expect(feed, [dict(base, bid="99.875", ask="100.125")], "eligible")
        expect(feed, [dict(base, bid="99.875", ask="100.125000001"), earlier], "wide")
        expect(feed, [base, dict(earlier, ask=None)], "eligible")
        expect(feed, [], "missing")
    both = [
        ([base], [dict(base, ask_venue="Q", bid_venue="N")], True),
        ([base], [earlier], True),
        ([dict(base, ask=None), earlier], [base], False),
        ([base], [dict(base, bid=None), earlier], False),
        ([dict(base, ask=None)], [dict(base, bid=None)], False),
        ([base, at("08.0Z")], [base], False),
        ([base], [], False),
    ]
    for iex, sip, expected in both:
        assert ((_inspect("iex", iex), _inspect("sip", sip)) == ("eligible", "eligible")) is expected
    return dict(research_only=True, orders=0, observed_rows=0,
                synthetic_cases=sum(counts.values()) + len(both), single_feed=dict(counts),
                synthetic_pair_controls=len(both), jointly_eligible_controls=sum(c[2] for c in both))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
