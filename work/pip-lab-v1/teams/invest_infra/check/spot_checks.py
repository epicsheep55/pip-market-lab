"""Independent arithmetic, using integer ten-millionths of a dollar.

Run from project root with Python 3.12, bytecode off, isolated mode.
No broker calls, market data, files or outside libraries are needed.
"""
import json
from decimal import Decimal as D

S = 10_000_000
assert __debug__

def show(q):
    return format(D(q) / S, 'f')

def cents_cost(budget, shares, per_share, floor, overhead):
    """Commission units at 1/10,000 USD, overhead in basis points."""
    assert budget > 0 and shares > 0
    base = min(budget // 100, max(shares * per_share, floor) * (S // 10_000))
    extra = budget * overhead // 10_000
    return base, extra, base + extra

def scenario(name, unit_rate, flat, residual):
    n = 3100 * S
    legs = cents_cost(n, 10, unit_rate, flat, residual)
    # Each whole share is $310 for the flat-price illustration.
    def total(k):
        spend = k * 310 * S
        return spend + cents_cost(spend, k, unit_rate, flat, residual)[2]
    fit = max(k for k in range(1, 11) if total(k) <= n)
    assert fit == 9 and total(fit) <= n < total(fit+1)
    assert cents_cost(8*S, 1, unit_rate, flat, residual)[0] == 8*S//100
    assert cents_cost(40_000*S, 400, unit_rate, flat, residual)[0] == unit_rate * 400 * (S//10000)
    return dict(case=name, commission=show(legs[0]), other=show(legs[1]),
                leg=show(legs[2]), two_legs=show(legs[2]*2), all_in=show(total(10)),
                within_budget_whole_shares=fit, fits_debit=show(total(fit)),
                unspent=show(n-total(fit)))

def checks():
    cases = (('low', 35, 3500, 1), ('standard', 50, 10000, 5), ('stress', 50, 10000, 20))
    outcome = [scenario(*s) for s in cases]
    assert [D(a['leg']) for a in outcome] == [D('0.66'),D('2.55'),D('7.20')]
    assert [D(a['two_legs']) for a in outcome] == [D('1.32'),D('5.10'),D('14.40')]
    # One conversion with an equivalent USD 40,000 notional. These are alternatives.
    conversion = 40_000*S
    rate_only = conversion*2//100_000
    manual = max(2*S, rate_only)
    automatic = conversion*3//10_000
    assert rate_only == 8*S//10 and manual == 2*S and automatic == 12*S
    sale_fee = 3100*S*206//10_000_000
    assert D(show(sale_fee)) == D('0.06386')
    return dict(whole_shares=10, price_usd=310, gross_usd=3100,
                legs=outcome, conversion_usd=40000,
                manual_before_min=show(rate_only), manual=show(manual),
                automatic=show(automatic), single_sec_fee=show(sale_fee))

if __name__ == '__main__':
    print(json.dumps(checks(), sort_keys=True, indent=2))
