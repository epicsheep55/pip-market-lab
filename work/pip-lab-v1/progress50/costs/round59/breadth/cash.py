"""PIP-423. Changes in spendable microdollars at a caller-selected cutoff."""

from fractions import Fraction


def _whole(value, field, positive=False):
    if type(value) is not int or value < int(positive):
        raise ValueError("unknown or invalid " + field)
    return value


def balance(c, returned: int, closure: int) -> Fraction:
    """Caller supplies only cumulative new-deposit returns and separate costs to date.

    Unknown timing must be passed as unknown, never assumed settled. The caller
    binds rent to newly paid setup only, excluding all prior bridge backing.
    """
    if type(c) is not dict:
        raise ValueError("missing terms")
    refund = _whole(returned, "setup return")
    expense = _whole(closure, "separate closure expense")
    rent = _whole(c.get("rent"), "incremental setup")
    if refund > rent:
        raise ValueError("credit exceeds new setup")
    if c.get("bridge") not in ("none", "present", "new"):
        raise ValueError("unresolved bridge status")
    if _whole(c.get("size"), "size") not in (165, 170):
        raise ValueError("unresolved destination size")
    _whole(c.get("units"), "quantity", True)
    gross = _whole(c.get("back"), "minimum return", True)
    principal = _whole(c.get("principal"), "principal")
    entry = _whole(c.get("entry"), "entry fee")
    exit_fee = _whole(c.get("exit"), "sale fee")
    if (principal, entry, exit_fee) != (500_000, 50_000, 50_000):
        raise ValueError("different principal or leg charges")
    sol, usdc = c.get("sol"), c.get("usdc")
    if any(type(rate) is not Fraction or rate <= 0 for rate in (sol, usdc)):
        raise ValueError("missing or invalid exact rate")
    receipts = gross * min(usdc, 1)
    debit = principal * max(usdc, 1)
    lamports_paid = entry + exit_fee + rent - refund + expense
    return receipts - debit - lamports_paid * (sol / 1_000)


def evaluate(c):
    """Counterfactual endpoints without a separate charge or assumed timing."""
    return dict(immediate=balance(c, 0, 0), released=balance(c, c["rent"], 0))


def tests():
    base = dict(principal=500_000, units=7, back=500_150, size=165, bridge="none",
                rent=100_000, entry=50_000, exit=50_000, cap=620_000, floor=420_000,
                sol=Fraction(1), usdc=Fraction(1))
    present = base | dict(bridge="present")
    new = base | dict(bridge="new", rent=175_000)
    endpoints = [
        (base, -50, 50),
        (present, -50, 50),
        (new, -125, 50),
        (base | dict(usdc=Fraction(999, 1000)), Fraction(-11003, 20), Fraction(-9003, 20)),
        (base | dict(usdc=Fraction(1001, 1000)), -550, -450),
        (base | dict(sol=Fraction(1, 3)), Fraction(250, 3), Fraction(350, 3)),
    ]
    for case, before, after in endpoints:
        result = evaluate(case)
        if (result != dict(immediate=before, released=after)
                or any(type(x) is not Fraction for x in result.values())):
            raise AssertionError((before, after, result))

    # Only amounts available by the cutoff count. The closure charge is
    # separate from the sale fee and appears once in the cumulative totals.
    events = ((5, 20_000, 0), (10, 30_000, 0), (15, 50_000, 1_000))
    cutoffs = ((4, -50), (5, -30), (9, -30), (10, 0), (14, 0), (15, 49), (20, 49))
    for cutoff, expected in cutoffs:
        returned = sum(t for at, t, cost in events if at <= cutoff)
        closure = sum(cost for at, t, cost in events if at <= cutoff)
        if balance(present, returned, closure) != expected:
            raise AssertionError("backdated return or duplicate charge")
    neighbors = ((49_999, Fraction(1, 1000)), (50_000, 0), (50_001, Fraction(-1, 1000)))
    for cost, expected in neighbors:
        if balance(base, 100_000, cost) != expected:
            raise AssertionError("whole lamport boundary")

    invalid = [
        (present, 100_001, 0), (present, 175_000, 0), (base, None, 0),
        (base, 0, None), (base, -1, 0), (base, 0, -1), (base, False, 0),
        (base, 0, False), (base, Fraction(1), 0), (base, 0, "0"),
    ]
    invalid.extend((base | {field: value}, 0, 0) for field, value in (
        ("bridge", "unknown"), ("size", None), ("rent", None), ("rent", -1),
        ("entry", None), ("exit", None), ("principal", 499_999), ("units", 0),
        ("back", None), ("back", 0), ("sol", 1), ("usdc", Fraction(0)),
    ))
    for case, refund, expense in invalid:
        try:
            balance(case, refund, expense)
        except ValueError:
            continue
        raise AssertionError("accepted unresolved amount or unsupported credit")
    return len(endpoints) + len(cutoffs) + len(neighbors) + len(invalid)
