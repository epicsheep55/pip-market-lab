"""PIP-416. Gross cash replacement thresholds, separate from opening tests."""

from fractions import Fraction
from math import ceil


def _count(value, name):
    if type(value) is not int or value < 0:
        raise ValueError("expected nonnegative whole " + name)
    return value


def recover(c, returned_lamports: int) -> int:
    """Use only cumulative newly paid setup actually returned by the cutoff.

    The caller supplies the dated total. A promise, a later receipt and any
    earlier account's backing contribute zero at the current cutoff.
    """
    returned = _count(returned_lamports, "returned lamports")
    principal = _count(c.get("principal"), "micro-USDC")
    entry = _count(c.get("entry"), "entry fee lamports")
    sale = _count(c.get("exit"), "sale fee lamports")
    destination = _count(c.get("destination"), "destination lamports")
    bridge_rent = _count(c.get("bridge_rent"), "bridge lamports")
    rent = _count(c.get("rent"), "new setup lamports")
    bridge = c.get("bridge")
    if bridge not in ("none", "present", "new") or not principal:
        raise ValueError("unknown bridge status or missing principal")
    if not destination or (bridge == "new" and not bridge_rent):
        raise ValueError("missing new setup amount")
    if rent != destination + (bridge_rent if bridge == "new" else 0):
        raise ValueError("incremental setup disagrees with bridge status")
    if returned > rent:
        raise ValueError("return exceeds newly paid deposits")
    sol, usdc = c.get("sol"), c.get("usdc")
    if any(type(x) is not Fraction or x <= 0 for x in (sol, usdc)):
        raise ValueError("expected positive exact conversion rates")
    debit = principal * max(1, usdc)
    remaining = (entry + sale + rent - returned) * (sol / 1_000)
    # Round only the gross receipt. Restoring spendable cash permits equality.
    return ceil((debit + remaining) / min(1, usdc))


def evaluate(c):
    """Two conditional endpoints. Neither assumes a refund at opening."""
    return dict(recover_locked=recover(c, 0), recover_released=recover(c, c.get("rent")))


def tests():
    """Synthetic rates and deposit sizes only."""
    base = dict(principal=500_000, size=170, bridge="none", entry=21, exit=50,
                cap=620_000, floor=420_000, destination=31, bridge_rent=19,
                rent=31, sol=Fraction(1000), usdc=Fraction(1))
    present = base | dict(bridge="present")
    new = base | dict(bridge="new", rent=50)
    half = base | dict(sol=Fraction(500))
    endpoints = [
        (base, 500_102, 500_071),
        (present, 500_102, 500_071),
        (new, 500_121, 500_071),
        (half, 500_051, 500_036),
        (base | dict(usdc=Fraction(1001, 1000)), 500_602, 500_571),
        (base | dict(usdc=Fraction(999, 1000)), 500_603, 500_572),
    ]
    for case, locked, released in endpoints:
        result = evaluate(case)
        if (result != dict(recover_locked=locked, recover_released=released)
                or any(type(n) is not int for n in result.values())):
            raise AssertionError((case, result))

    # These are actual returns in the synthetic timeline. The second one
    # cannot reduce the gross cash requirement at the first receipt.
    receipts = ((10, 12), (20, 38))
    checkpoints = ((9, 500_121), (10, 500_109), (19, 500_109), (20, 500_071))
    for cutoff, expected in checkpoints:
        received = sum(amount for at, amount in receipts if at <= cutoff)
        if recover(new, received) != expected or new["rent"] != 50:
            raise AssertionError("backdated return or altered original debit")
    for returned, expected in ((1, 500_051), (2, 500_050)):
        if recover(half, returned) != expected:
            raise AssertionError("fractional credit rounded too early")
    bad = [
        (present, 32), (present, 50), (new, 51), (base, -1), (base, True),
        (base, None), (base, Fraction(1)), (present | dict(rent=50), 0),
        (new | dict(rent=31), 0), (base | dict(bridge="unknown"), 0),
        (base | dict(entry=None), 0), (base | dict(exit=False), 0),
        (base | dict(rent=None), 0), (base | dict(sol=Fraction(0)), 0),
        (base | dict(usdc=1), 0), (base | dict(principal=0), 0),
    ]
    for case, amount in bad:
        try:
            recover(case, amount)
        except ValueError:
            continue
        raise AssertionError(("invalid return or terms", case, amount))
    return len(endpoints) + len(checkpoints) + 2 + len(bad)
