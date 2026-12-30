"""Synthetic model of archived exchange.py:175-201, called at line 250.

The caller's route, minimum, price, timing and preflight checks are separate.
The shared input represents parsed token and quarantine maps. The quarantine
flag covers a match on the canonical account or its wrapped-token mint.
"""


def accepts(c):
    # Lines 183-190. A non-writing return skips even the quarantine check.
    if not c["reverse"]:
        return True
    if c["quarantine"]:
        return False
    raw = c["listing"]
    if raw is None:
        # Lines 199-201. Both refer to the owner's bridge on the forward leg.
        return c["setup"] and c["forward"]

    # Lines 191-198. An invalid listing cannot fall back to forward setup.
    # In this synthetic interface None means an omitted program field. The
    # archived dict.get defaults on omission only, never on explicit null.
    return (c["canonical"] and c["program"] in (None, "spl")
            and type(c["decimals"]) is int and c["decimals"] == 9
            and type(raw) is int and 0 <= raw < 2**64)


def tests():
    base = dict(reverse=True, quarantine=False, listing=0, canonical=True,
                program="spl", decimals=9, setup=False, forward=True)
    cases = (
        ({}, True),
        (dict(listing=1, forward=False), True),
        (dict(listing=2**64 - 1), True),
        (dict(listing=2**64), False),
        (dict(listing=-1), False),
        (dict(listing=False), False),
        (dict(listing="0"), False),
        (dict(program=None), True),
        (dict(program="other", setup=True), False),
        (dict(decimals=8), False),
        (dict(decimals="9"), False),
        (dict(canonical=False, setup=True), False),
        (dict(quarantine=True), False),
        (dict(listing=None), False),
        (dict(listing=None, setup=True), True),
        (dict(listing=None, forward=False, setup=True), False),
        (dict(listing=None, forward=False), False),
        (dict(listing=None, quarantine=True, setup=True), False),
        (dict(reverse=False, listing=None, quarantine=True), True),
        (dict(reverse=False, listing=-1, program="other"), True),
        (dict(listing=7, before=7, after=0, cleanup=True), True),
        (dict(delegate=True, frozen=True, native=None, quote_age=300), True),
    )
    for changes, expected in cases:
        assert accepts(base | changes) is expected, changes
    return len(cases)
