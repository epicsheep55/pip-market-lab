"""Offline IL-only tests. Budgets and cash flows in US cents, quotes in agorot."""


def _ceil(n, d):
    return -(-n // d)


def _debit(q):
    # 0.1% of exactly 2,000 agorot per share is exactly 2 agorot.
    local = 2000 * q + max(100, 2 * q)
    return _ceil(local * 800, 2793)


def _recovery(gross):
    # Rounding up the proportional fee equals rounding down retained proceeds.
    local = min(gross - 100, gross * 999 // 1000)
    return local * 399 // 1400


def _root(usd_cents):
    # Require BOTH possible deductions to leave enough local money.
    after_charges = _ceil(usd_cents * 1400, 399)
    return max(after_charges + 100, _ceil(after_charges * 1000, 999))


def _expected(cents, variant, sale):
    floor = 1 if variant == "single" else 2
    # Quantity is subject to two upper bounds, since the larger charge applies.
    available = cents * 2793 // 800
    q = min((available - 100) // 2000, available // 2002)
    out = dict(status="ineligible", units=0, min_budget=_debit(floor), debit=None,
               recovery=None, net=None, buy_gross=None, sell_gross=None, buy_fee=None,
               sell_fee=None, be_gross=None, be_price=None, positive_gross=None, positive_price=None)
    if q < floor:
        assert cents < out["min_budget"]
        return out
    debit = _debit(q)
    assert debit <= cents < _debit(q + 1)
    out.update(status="open", units=q, debit=debit, buy_gross=2000*q, buy_fee=max(100, 2*q))
    if not sale:
        return out
    gross = q * 2014
    received = _recovery(gross)
    net = received - debit
    out.update(status="gain" if net > 0 else "loss" if net < 0 else "flat",
               recovery=received, net=net, sell_gross=gross, sell_fee=max(100, _ceil(gross, 1000)))
    for label, needed in (("be", debit), ("positive", debit+1)):
        ticket = _root(needed)
        px = _ceil(ticket, q)
        assert _recovery(ticket-1) < needed <= _recovery(ticket)
        assert _recovery((px-1)*q) < needed <= _recovery(px*q)
        out[label + "_gross"], out[label + "_price"] = ticket, px
    return out


def _cases():
    # The single-share variant is the explicitly isolated $8 diagnostic only.
    yield 800, "single", True
    yield 800, "single", False
    for cents in (800, 4_000_000):
        yield cents, "standard", True
        yield cents, "standard", False
    # Each side of the share minimum, odd lots, and fee-floor crossing.
    for units in (2, 3, 49, 50, 51):
        cost = _debit(units)
        for cents in (cost-1, cost, cost+1):
            yield cents, "standard", True


def check(ticket):
    """One case per input triple, regardless of the number of output fields."""
    # Even continuous cash at proportional rates only falls short of break-even.
    assert 1007 * 999 * 399**2 < 1000 * 1001 * 400**2
    for count, (funds, variant, sale) in enumerate(_cases(), 1):
        actual = ticket("IL", funds, variant, sale)
        expected = _expected(funds, variant, sale)
        for key, value in expected.items():
            assert key in actual and type(actual[key]) is type(value) and actual[key] == value, (
                funds, variant, sale, key, value, actual.get(key))
    return count
