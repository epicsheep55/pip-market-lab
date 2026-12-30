"""Static identity and per-record arithmetic for a hypothetical wrapped bridge.

Absence is not proof of eligibility. A separate reader checks existence,
consistency across records, and preservation. Quarantine is checked separately.
All line references below are to entry_clock/boundary3/scratch/live.
"""


def _unsigned(value, minimum=0):
    # rpc.py 82-96, preflight.py 35,64-66. The upper endpoint is 2**64 - 1.
    return type(value) is int and minimum <= value < (1 << 64)


def accepts(c):
    """Check only supplied records. Missing ones are left to the path checks."""
    listed = c["listing"]
    if listed is None and c["before"] is None and c["after"] is None:
        return True

    # tokens.py 47-50 and exchange.py 191-197. None here encodes omission
    # of original-program metadata, not an explicit null in a provider row.
    if c["program"] not in ("spl", None):
        return False
    if any(c[field] is not False for field in ("other_owner", "delegate", "close", "frozen")):
        return False
    if listed is not None:
        # rpc.py 145-165 skips a noncanonical row. It cannot supply a reusable
        # listing. Parsed delegatedAmount must be absent/null, even a present
        # zero fails. That field is not the raw grant in this interface.
        if (c["canonical"] is not True or not _unsigned(listed)
                or type(c["decimals"]) is not int or c["decimals"] != 9):
            return False

    # preflight.py 84-93,134-157,295,335. The decoded raw grant is zero.
    # Native reserve is a positive stored amount, not a fresh rent quote.
    # _checked_token's lower bound is strengthened to equality by _spl.
    for amount_field, total_field in (("before", "lamports"), ("after", "end_lamports")):
        amount = c[amount_field]
        if amount is None:
            continue
        total = c[total_field]
        if (type(c["grant"]) is not int or c["grant"] != 0
                or not _unsigned(amount) or not _unsigned(c["native"], 1)
                or not _unsigned(total, 1) or total != c["native"] + amount):
            return False
    return True


def tests():
    """Count independent synthetic records, including deliberate scope controls."""
    limit = 18_446_744_073_709_551_615
    default = dict(listing=0, before=0, after=0, decimals=9, program="spl",
                   canonical=True, delegate=False, grant=0, close=False,
                   frozen=False, other_owner=False, native=754_475,
                   lamports=754_475, end_lamports=754_475)
    cases = (
        ("empty", True, {}),
        ("funded", True, dict(listing=31, before=31, after=31,
                              lamports=754_506, end_lamports=754_506)),
        ("omitted original metadata", True, dict(program=None)),
        ("other program", False, dict(program="other")),
        ("skipped parsed row cannot fund reuse", False, dict(canonical=False)),
        ("wrong precision", False, dict(decimals=6)),
        ("text precision", False, dict(decimals="9")),
        ("wrong holder", False, dict(other_owner=True)),
        ("frozen", False, dict(frozen=True)),
        ("delegate despite zero grant", False, dict(delegate=True)),
        ("other close authority", False, dict(close=True)),
        ("grant with no delegate", False, dict(grant=1)),
        ("missing raw grant", False, dict(grant=None)),
        ("boolean raw grant", False, dict(grant=False)),
        ("text raw grant", False, dict(grant="0")),
        ("unsigned maximum listing", True, dict(listing=limit, before=None, after=None)),
        ("listing outside u64", False, dict(listing=limit + 1)),
        ("negative listing", False, dict(listing=-1)),
        ("boolean listing", False, dict(listing=False)),
        ("negative raw before", False, dict(before=-1, lamports=754_474)),
        ("boolean raw after", False, dict(after=False)),
        ("zero reserve", False, dict(native=0, before=1, after=1, lamports=1, end_lamports=1)),
        ("missing native marker", False, dict(native=None)),
        ("historical reserve", True, dict(native=7, lamports=7, end_lamports=7)),
        ("before short", False, dict(lamports=754_474)),
        ("before excess", False, dict(lamports=754_476)),
        ("after short", False, dict(end_lamports=754_474)),
        ("after excess", False, dict(end_lamports=754_476)),
        ("largest total", True, dict(native=1, listing=limit - 1, before=limit - 1,
                                     after=limit - 1, lamports=limit, end_lamports=limit)),
        ("reserve plus amount overflows", False, dict(native=1, before=limit,
                                                     lamports=limit + 1, after=None)),
        ("before only mismatched", False, dict(after=None, lamports=754_476)),
        ("after only mismatched", False, dict(listing=None, before=None, end_lamports=754_476)),
        ("parsed only", True, dict(before=None, after=None, native=None, grant=None)),
        ("new raw account only", True, dict(listing=None, before=None, lamports=None)),
        ("no record to validate", True, dict(listing=None, before=None, after=None,
                                             native=None, lamports=None, end_lamports=None)),
        ("amount preservation checked elsewhere", True, dict(after=1, end_lamports=754_476)),
    )
    for name, expected, changes in cases:
        assert accepts(dict(default, **changes)) is expected, name
    return len(cases)
