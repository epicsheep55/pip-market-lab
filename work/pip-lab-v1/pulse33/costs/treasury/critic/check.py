"""Preregistered fictional bill only. No external reads, dates or rollovers."""
from fractions import Fraction as F


def _nearest(number):
    whole, partial = divmod(number.numerator, number.denominator)
    if 2 * partial == number.denominator:
        raise ValueError("undetermined tie rule")
    return whole + int(2 * partial > number.denominator)


def _ceil(number):
    return -(-number.numerator // number.denominator)


def _fixed(integer, digits):
    a, b = divmod(integer, 10**digits)
    return f"{a}.{b:0{digits}d}"


def _quote():
    # The first rate uses face value and 360 days. The second uses price and 365.
    face = F(100)
    discount = face * F(4, 100) * F(28, 360)
    micros = _nearest((face - discount) * 1_000_000)
    price = F(micros, 1_000_000)
    annual_pct = (face - price) / price * F(365, 28) * 100
    return price, _fixed(micros, 6), _fixed(_nearest(annual_pct * 1000), 3)


def _row(budget, fee, price):
    # Enumerate eligible face increments before the issue price can be observed.
    n = 0
    while (n + 1) * 10_000 + fee <= budget:
        n += 1
    d = dict(budget_cents=budget, fee_each_cents=fee, funded=n > 0,
             face_cents=n*10_000, debit_cents=0, idle_cents=budget, ending_cents=budget,
             gross_discount_cents=None, received_cents=None, net_cents=None)
    if not n:
        return d
    paid = _ceil(n * price * 100)
    debit = paid + fee
    remaining = budget - debit
    maturity = n*10_000 - fee
    change = remaining + maturity - budget
    if remaining < 0 or change != n*10_000 - paid - 2*fee:
        raise ValueError("funding or conservation")
    return dict(d, debit_cents=debit, idle_cents=remaining,
                gross_discount_cents=n*10_000-paid, received_cents=maturity,
                net_cents=change, ending_cents=remaining+maturity)


def _fields(obj, want):
    if type(obj) is not dict:
        raise ValueError("expected dictionary")
    for k, val in want.items():
        if k not in obj or type(obj[k]) is not type(val) or obj[k] != val:
            raise ValueError(k)


def check(result):
    """Return the number of distinct, independently reconstructed funding cases."""
    _fields(result, dict(research_only=True, orders=0, observations=0, historical=None))
    _fields(result.get("source"), dict(http=503))
    price, label, investment = _quote()
    demo = result.get("illustration")
    _fields(demo, dict(days=28, discount_pct="4.000", price_per_100=label, investment_pct=investment))
    rows = demo.get("cases")
    if type(rows) is not list or len(rows) != 4:
        raise ValueError("four cases required")
    expected = {(b, f): _row(b, f, price) for b in (800, 4_000_000) for f in (100, 500)}
    for row in rows:
        if type(row) is not dict or any(type(row.get(k)) is not int for k in ("budget_cents","fee_each_cents")):
            raise ValueError("case identity")
        key = row["budget_cents"], row["fee_each_cents"]
        if key not in expected:
            raise ValueError("unsupported or repeated case")
        _fields(row, expected.pop(key))
    return len(rows)


def rounding():
    """Distinct precision challenge, comparing only aggregation, holding fees fixed."""
    price = _quote()[0]
    separate = _ceil(price * 100)
    rows = []
    for n in range(1, 400):
        aggregate = _ceil(price * 100 * n)
        if separate * n > aggregate:
            rows.append((n, aggregate, separate*n))
    if not rows:
        raise AssertionError("rounding control did not distinguish aggregate purchases")
    return rows[0], rows[-1]
