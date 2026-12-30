"""PIP-334 synthetic challenge. Constants fixed before the first assessment."""
from fractions import Fraction


PRINCIPAL = 500_000
LIMIT = 620_000
FLOOR = Fraction(95, 100)
SALES = (514_999, 515_000, 515_001)
RENTS = (99_999, 100_000, 100_001)
SWAPS = ((19_999, 20_001), (20_001, 19_999), (0, 40_000), (40_000, 0))


def challenge(assess, sample):
    """Count input packets checked, not the number of assertions."""
    checked = 0

    def one(sale, rent, entry, exit_cost, invented=False):
        nonlocal checked
        packet = sample()
        terms = packet["terms"]
        assert terms["principal"] == PRINCIPAL and packet["par"] is True
        terms["sale_minimum"] = sale
        terms["rent"] = rent
        terms["entry_fees"]["network"] = entry
        terms["exit_fees"]["network"] = exit_cost
        if invented:
            # No receipt, issuer or price record exists for any of these labels.
            keys = sorted(packet["origins"])
            assert len(keys) == 9
            packet["origins"] = {k: f"invented-{i}" for i, k in enumerate(keys)}

        recovery = Fraction(sale, PRINCIPAL) - Fraction(entry + exit_cost, PRINCIPAL)
        budget_used = Fraction(PRINCIPAL + entry + rent, LIMIT)
        expected = "within" if recovery >= FLOOR and budget_used <= 1 else "outside"
        out = assess(packet)
        case = (sale, rent, entry, exit_cost, invented)
        assert out["status"] == expected, (case, out["status"], expected)
        figures = out["figures"]
        assert type(figures) is dict, case
        targets = {
            "net_recovery": recovery * PRINCIPAL,
            "debit": budget_used * LIMIT,
            "entry_room": (1 - budget_used) * LIMIT,
            "fee_room": (recovery - FLOOR) * PRINCIPAL,
        }
        for field, target in targets.items():
            assert type(figures[field]) is int and figures[field] == target, (case, field, target)
        checked += 1
        return out["status"], tuple(figures[k] for k in targets)

    # Independent crossings of the recovery boundary and the all-in debit limit.
    grid = {(s, r): one(s, r, 20_000, 20_000) for s in SALES for r in RENTS}
    assert grid[514_999, 100_000][0] == "outside"
    assert grid[515_000, 100_000][0] == "within"

    # Moving costs between legs leaves net recovery fixed but can exhaust cash at entry.
    paired = [one(515_000, 100_000, e, x) for e, x in SWAPS]
    assert [status for status, _ in paired] == ["within", "outside", "within", "outside"]
    assert all(amounts[0] == 475_000 for _, amounts in paired)

    # The same arithmetic with nine invented IDs demonstrates why a numerical
    # result cannot by itself show the presence of real evidence.
    assert one(515_000, 100_000, 20_000, 20_000, invented=True) == grid[515_000, 100_000]
    return checked
