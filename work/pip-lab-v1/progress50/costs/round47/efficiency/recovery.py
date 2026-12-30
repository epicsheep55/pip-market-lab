"""Fixed-cost break-even amounts on recorded principal, without reinvestment."""
from fractions import Fraction


def measure(sales: int, principal: Fraction, needed: Fraction) -> dict:
    """Amounts enter in dollars. The two outputs express the same recovery."""
    if type(sales) is not int or sales < 0:
        raise ValueError("sales must be a nonnegative count")
    if any(type(x) not in (Fraction, int) or x < 0 for x in (principal, needed)):
        raise ValueError("principal and recovery must be nonnegative and exact")
    if not sales:
        return {"cents": None, "uplift_pct": None}
    if not principal:
        raise ValueError("closed sales require recorded principal")
    amount = Fraction(needed)
    cents = 100 * amount / sales
    uplift_pct = 100 * amount / principal
    assert cents * sales / 100 == amount
    assert principal * uplift_pct / 100 == amount
    return {"cents": cents, "uplift_pct": uplift_pct}


def tests() -> int:
    # Uneven lots. The same original dollars can be used several times.
    lots = (Fraction(42, 100), Fraction(58, 100), Fraction(60, 100))
    principal = sum(lots)
    needed = Fraction(24, 1000)
    out = measure(len(lots), principal, needed)
    assert out["cents"] == Fraction(4, 5)
    assert out["uplift_pct"] == Fraction(3, 2)
    proportional = [lot * out["uplift_pct"] / 100 for lot in lots]
    assert proportional == [Fraction(n, 10000) for n in (63, 87, 90)]
    assert sum(proportional) == needed == len(lots) * out["cents"] / 100
    # Duplicating the identical ledger scales both totals without compounding.
    assert measure(6, principal * 2, needed * 2) == out
    assert measure(6, principal, needed)["uplift_pct"] == out["uplift_pct"]
    assert measure(6, principal, needed)["cents"] == out["cents"] / 2
    # One millionth of a dollar is still a deficit. Exactly zero is break-even.
    unit = Fraction(1, 1000000)
    tiny = measure(3, principal, unit)
    assert tiny == {"cents": Fraction(1, 30000), "uplift_pct": Fraction(1, 16000)}
    assert all(x > 0 for x in tiny.values())
    even = measure(3, principal, Fraction(0))
    assert all(type(x) is Fraction and x == 0 for x in even.values())
    assert measure(0, Fraction(0), Fraction(0)) == {"cents": None, "uplift_pct": None}
    bad = [(1, 0, unit), (1, principal, -unit), (True, principal, unit),
           (1, None, unit), (-1, principal, unit), (1, principal, None)]
    for args in bad:
        try:
            measure(*args)
        except ValueError:
            continue
        raise AssertionError("invalid basis or amount accepted")
    return 11 + len(bad)
