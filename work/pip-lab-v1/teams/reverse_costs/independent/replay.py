"""Pure per-scenario verifier. No imports, account access, tracing or output."""


def _upper(n, d):
    return (n + d - 1) // d


def _charges(volume, rates):
    return tuple((volume * r + 9_999) // 10_000 for r in rates)


def _released(available, backing, added):
    # Round the remaining inventory up instead of rounding the released amount down.
    return available - _upper(available * backing, backing + added)


def evaluate(x, y, physical, rates, mark, cut, post_buy):
    """Return status, gross micro-USDC after venue costs and net after two network legs."""
    if (type(post_buy) is not bool or type(cut) is not int or not 0 <= cut < 10_000
            or not all(type(z) is int and z > 0 for z in (x, y, physical, mark))
            or type(rates) is not tuple or len(rates) != 4
            or not all(type(r) is int and 0 <= r <= 10_000 for r in rates)):
        raise ValueError("Invalid numeric scenario")
    remaining = 10_000 - cut
    budget = (62_000_000_000 * remaining) // mark
    if budget == 0:
        return "entry_no_lamports", None, None
    candidate = budget * 10_000 // (10_000 + sum(rates))
    charges = _charges(candidate, rates)
    paid = min(candidate, budget - sum(charges))
    if paid < 2:
        return "entry_net_zero", None, None
    effective = paid - 1
    received = _released(x, y, effective)
    if not received:
        return "entry_lot_zero", None, None
    if received < _upper(99 * effective * x, 100 * y):
        return "entry_impact", None, None
    if post_buy:
        x -= received
        y += paid + charges[0]
        physical += paid + charges[0]
    gross = _released(y, x, received)
    if not gross:
        return "exit_gross_zero", None, None
    sale_charges = _charges(gross, rates)
    if physical + sale_charges[0] < gross:
        return "exit_reserve", None, None
    net = gross - sum(sale_charges)
    if net < 1:
        return "exit_cost", None, None
    if gross < _upper(99 * received * y, 100 * x):
        return "exit_impact", None, None
    proceeds = net * mark * remaining // 10_000_000_000_000
    if not proceeds:
        return "exit_rounded_zero", None, None
    leg = _upper(mark, 20_000)
    return "priced", proceeds, proceeds - 2 * leg
