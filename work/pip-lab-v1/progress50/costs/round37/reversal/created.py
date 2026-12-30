"""Incremental bridge deposit only. Identity, clocks, route and payer are separate."""

# The study's 165-byte cost, not a required historical reserve for an existing row.
# See teams/refund_test/README.md and archived live/preflight.py:298-303.
NEW_DEPOSIT = 754_475


def _whole(value, minimum=0):
    return type(value) is int and minimum <= value < 2**64


def _funded(raw, native, total):
    # preflight.py:134-157. The bridge needs exact backing, not just a lower bound.
    return (_whole(raw) and _whole(native, 1) and _whole(total, 1)
            and total == native + raw)


def charge(c) -> int | None:
    listed, before, after = c["listing"], c["before"], c["after"]
    writable, setup = c["forward"], c["setup"]
    if type(writable) is not bool or type(setup) is not bool:
        return None

    # preflight.py:185-190, 285-297. Even an empty listing is a present row.
    # Explicit setup on a present account alone does not mean it was created.
    if setup and not writable:
        return None
    if before is None:
        if listed is not None:
            return None
        if not writable:
            return 0 if after is None else None
        if not setup:
            return None
        expected_lamports, expected_raw, deposit = NEW_DEPOSIT, 0, NEW_DEPOSIT
    else:
        if not _whole(listed) or listed != before or not _funded(before, c["native"], c["lamports"]):
            return None
        expected_lamports, expected_raw, deposit = c["lamports"], listed, 0

    # preflight.py:330-340. A null post-record is allowed outside the writable
    # set. If present, both the lamports and the zero raw delta must reconcile.
    if after is None:
        return None if writable else 0
    if not _funded(after, c["native"], c["end_lamports"]):
        return None
    if c["end_lamports"] != expected_lamports or after != expected_raw:
        return None
    return deposit


def tests() -> int:
    empty = dict(listing=0, before=0, after=0, native=754_475,
                 lamports=754_475, end_lamports=754_475, forward=True, setup=False)
    positive = dict(empty, listing=13, before=13, after=13, native=700_000,
                    lamports=700_013, end_lamports=700_013)
    new = dict(empty, listing=None, before=None, lamports=None, setup=True)
    unused = dict(new, setup=False, forward=False, after=None, native=None, end_lamports=None)
    cases = (
        ("existing", empty, 0),
        ("existing with setup", dict(empty, setup=True), 0),
        ("existing different reserve", dict(empty, native=810_000, lamports=810_000,
                                             end_lamports=810_000), 0),
        ("positive unchanged", positive, 0),
        ("positive with setup", dict(positive, setup=True), 0),
        ("listed empty disappeared", dict(new, listing=0), None),
        ("unlisted appeared", dict(empty, listing=None), None),
        ("listed raw mismatch", dict(positive, listing=12), None),
        ("listing disappeared even when unused", dict(unused, listing=0), None),
        ("prior balance lost", dict(positive, after=0, end_lamports=700_000), None),
        ("extra raw unit", dict(positive, after=14, end_lamports=700_014), None),
        ("changed raw with fixed total", dict(positive, after=12), None),
        ("missing native", dict(positive, native=None), None),
        ("zero reserve", dict(positive, native=0, lamports=13, end_lamports=13), None),
        ("unbacked at start", dict(positive, lamports=700_012), None),
        ("excess at start", dict(positive, lamports=700_014), None),
        ("one short at end", dict(positive, end_lamports=700_012), None),
        ("one extra at end", dict(positive, end_lamports=700_014), None),
        ("writable row disappeared", dict(empty, after=None), None),
        ("create empty", new, 754_475),
        ("new without setup", dict(new, setup=False), None),
        ("new without final record", dict(new, after=None), None),
        ("creation short one", dict(new, native=754_474, end_lamports=754_474), None),
        ("creation over one", dict(new, native=754_476, end_lamports=754_476), None),
        ("created nonempty", dict(new, native=754_474, after=1), None),
        ("unused absent", unused, 0),
        ("unused unchanged", dict(positive, forward=False), 0),
        ("unused omitted after", dict(positive, forward=False, after=None, end_lamports=None), 0),
        ("unused unexpected row", dict(new, forward=False, setup=False), None),
        ("unused setup", dict(unused, setup=True), None),
        ("unused reported change", dict(positive, forward=False, end_lamports=700_012), None),
        ("false listing", dict(empty, listing=False), None),
        ("missing closing funding", dict(new, end_lamports=None), None),
    )
    for label, c, expected in cases:
        actual = charge(c)
        assert type(actual) is type(expected) and actual == expected, (label, actual, expected)
    return len(cases)
