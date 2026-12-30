"""Separate whole-lamport headroom at a specified hypothetical gross return.

The three maxima hold all other costs fixed. They cannot be added and do not
change any fee ceiling. All dollar calculations are in exact microdollars.
"""
from fractions import Fraction as F
from math import ceil, floor


def evaluate(c, back: int):
    """Use whole micro-USDC for principal and back, lamports for fees and rent."""
    fields = ("principal", "entry", "exit", "destination", "bridge_rent", "rent", "floor", "cap")
    if (type(c) is not dict or type(back) is not int or back < 0
            or any(type(c.get(k)) is not int or c[k] < 0 for k in fields)
            or any(type(c.get(k)) is not F or c[k] <= 0 for k in ("sol", "usdc"))):
        raise ValueError("explicit whole amounts and positive exact rates required")
    bridge = c.get("bridge")
    if (bridge not in ("none", "present", "new") or c.get("size") not in (165, 170)
            or c["destination"] <= 0 or (bridge == "new" and c["bridge_rent"] <= 0)
            or c["rent"] != c["destination"] + (c["bridge_rent"] if bridge == "new" else 0)):
        raise ValueError("inconsistent incremental setup")
    unit, rate = c["sol"] / 1000, c["usdc"]
    proceeds_rate = min(rate, F(1))
    principal = c["principal"] * max(rate, F(1))
    floor_value = c["principal"] * proceeds_rate
    entry, exit_fee = c["entry"], c["exit"]
    debit = principal + (entry + c["rent"]) * unit
    proceeds = back * proceeds_rate
    room_cap = c["cap"] - debit
    room_return = proceeds - (entry + exit_fee) * unit - F(95, 100) * principal
    room_mark = min(proceeds, F(97, 100) * floor_value) - exit_fee * unit - F(85, 100) * debit
    if floor_value < c["floor"] or room_cap < 0 or room_return < 0 or room_mark <= 0:
        return dict(passes=False, extra_entry=None, extra_deposit=None, extra_exit=None)

    # Entry and deposit raise the stop threshold by 85% of their value.
    # Exit consumes the full mark. Only network charges reduce 95% recovery.
    cap = floor(room_cap / unit)
    recovery = floor(room_return / unit)
    debit_mark = ceil(room_mark / (F(85, 100) * unit)) - 1
    exit_mark = ceil(room_mark / unit) - 1
    return dict(passes=True, extra_entry=min(cap, recovery, debit_mark),
                extra_deposit=min(cap, debit_mark), extra_exit=min(recovery, exit_mark))


def tests():
    """Synthetic hand thresholds and independent forward checks at both neighbors."""
    base = dict(principal=500_000, entry=3000, exit=2000, destination=10_000,
                bridge_rent=7000, rent=10_000, size=165, bridge="none",
                floor=420_000, cap=620_000, sol=F(1000), usdc=F(1))
    count = 0

    def forward(c, back, de=0, dr=0, dx=0):
        p, rate = c["principal"], c["usdc"]
        cost = max(p * rate, p)
        sale = min(back * rate, back)
        scale = c["sol"]
        purchase = 1000 * cost + (c["entry"] + de + c["rent"] + dr) * scale
        return (min(p * rate, p) >= c["floor"] and purchase <= 1000 * c["cap"]
                and 1000 * sale - (c["entry"] + de + c["exit"] + dx) * scale >= 950 * cost
                and min(1000 * sale, 970 * p, 970 * p * rate) - (c["exit"] + dx) * scale
                > F(17, 20) * purchase)

    def verify(back, expected, **changes):
        nonlocal count
        c = dict(base, **changes)
        result = evaluate(c, back)
        if result["passes"] is not forward(c, back) or result["passes"] is not (expected is not None):
            raise AssertionError(("status", back, result))
        extras = tuple(result[k] for k in ("extra_entry", "extra_deposit", "extra_exit"))
        if extras != ((None, None, None) if expected is None else expected):
            raise AssertionError(("budget", back, expected, result))
        count += 1
        if expected is not None:
            for k, limit in zip(("de", "dr", "dx"), extras, strict=True):
                if type(limit) is not int or limit < 0 or not forward(c, back, **{k: limit}):
                    raise AssertionError(("last passing", k, limit))
                if forward(c, back, **{k: limit + 1}):
                    raise AssertionError(("first failure", k, limit + 1))
                count += 2

    verify(479_999, None)
    verify(480_000, (0, 49_352, 0))
    verify(480_001, (1, 49_354, 1), bridge="present")
    verify(600_000, (56_999, 56_999, 48_449), exit=500)
    verify(600_000, None, exit=500, destination=67_000, rent=67_000)
    verify(600_000, (0, 0, 0), exit=500, destination=66_999, rent=66_999)
    verify(600_000, (0, 0, 25_000), principal=600_000, bridge="new", rent=17_000)
    verify(600_000, None, principal=600_001, bridge="new", rent=17_000)
    verify(600_000, None, principal=420_000, usdc=F(999, 1000))
    verify(480_480, None, usdc=F(999, 1000))
    verify(480_481, (0, 49_353, 0), usdc=F(999, 1000))
    verify(480_949, None, usdc=F(1002, 1000))
    verify(480_950, (0, 49_470, 0), usdc=F(1002, 1000))
    # Exactly 430,200 would land on the strict mark and must fail.
    verify(478_551, (20, 430_199, 20), sol=F(50), entry=21_000, exit=50_000,
           destination=750_000, rent=750_000, size=170)
    for change in (dict(bridge="unknown"), dict(bridge="new"), dict(rent=None),
                   dict(entry=True), dict(exit=None), dict(usdc=F(0))):
        try:
            evaluate(dict(base, **change), 600_000)
        except ValueError:
            count += 1
        else:
            raise AssertionError("ambiguous inputs accepted")
    return count
