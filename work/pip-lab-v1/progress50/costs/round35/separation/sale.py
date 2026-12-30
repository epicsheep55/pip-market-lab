"""Gross sale floors for the two admission inequalities at a fixed principal.

The required floor assumes the best admissible mark. It grants no approval
and says nothing about an available quote, actual price or cash recovery.
"""
from fractions import Fraction
from math import ceil, floor


def evaluate(c):
    p = c['principal']
    lamport = Fraction(c['sol']) / 1000
    rate = Fraction(c['usdc'])
    proceeds_rate = min(rate, Fraction(1))
    debit = p * max(rate, Fraction(1))
    sale_fee = c['exit'] * lamport
    # The inclusive 95% check charges both network fees and excludes deposits.
    inclusive = Fraction(19, 20) * debit + c['entry'] * lamport + sale_fee
    need95 = ceil(inclusive / proceeds_rate)
    # A stop at equality fails, including when the maximum mark itself is equal.
    paid = debit + (c['entry'] + c['rent']) * lamport
    stop = Fraction(17, 20) * paid + sale_fee
    strict = floor(stop / proceeds_rate) + 1
    if p * proceeds_rate * Fraction(97, 100) <= stop:
        required, binding = None, 'impossible'
    else:
        required = max(need95, strict)
        binding = 'tie' if need95 == strict else ('95' if need95 > strict else 'stop')
    return dict(need95=need95, strict=strict, required=required, binding=binding)


def tests():
    # Synthetic inputs only. This scale makes a lamport exactly one tenth of
    # a microdollar. The mark at 500,100 is 485,097 and the 95% floor 485,095.
    base = dict(principal=500_100, sol=Fraction(100), usdc=Fraction(1),
                entry=50_000, exit=50_000, rent=0)
    examples = [
        (base, (485_095, 434_336, 485_095, '95')),
        (dict(base, rent=597_164), (485_095, 485_094, 485_095, '95')),
        (dict(base, rent=597_176), (485_095, 485_095, 485_095, 'tie')),
        (dict(base, rent=597_199), (485_095, 485_097, 485_097, 'stop')),
        (dict(base, rent=597_200), (485_095, 485_098, None, 'impossible')),
        (dict(base, rent=597_201), (485_095, 485_098, None, 'impossible')),
        # A gross floor above the mark can still satisfy both independent checks.
        (dict(base, principal=400_000), (390_000, 349_251, 390_000, '95')),
    ]
    count = 0
    for c, expected in examples:
        out = evaluate(c)
        assert (out['need95'], out['strict'], out['required'], out['binding']) == expected
        count += 1
    cases = [c for c, _ in examples] + [
        dict(base, usdc=Fraction(199, 200), sol=Fraction(121, 2), entry=21_000, rent=211_103),
        dict(base, usdc=Fraction(201, 200), sol=Fraction(121, 2), entry=21_000, rent=211_103),
    ]
    # Independently compare whole-unit candidates by clearing both conversion
    # denominators. Test the uncapped exit separately from the clipped mark.
    for c in cases:
        a, b = c['usdc'].as_integer_ratio()
        s, t = c['sol'].as_integer_ratio()
        cash_in = c['principal'] * max(a, b) * 1000 * t
        per_coin = min(a, b) * 1000 * t
        per_lamport = s * b
        network = (c['entry'] + c['exit']) * per_lamport
        outlay = cash_in + (c['entry'] + c['rent']) * per_lamport
        close_fee = c['exit'] * per_lamport
        cap100 = 97 * c['principal'] * per_coin

        def both(gross):
            quoted = gross * per_coin
            return (20 * (quoted - network) >= 19 * cash_in
                    and min(100 * quoted, cap100) - 100 * close_fee > 85 * outlay)

        out = evaluate(c)
        n, k = out['need95'], out['strict']
        assert type(n) is int and 20*((n-1)*per_coin-network) < 19*cash_in <= 20*(n*per_coin-network)
        count += 1
        assert type(k) is int and 20*((k-1)*per_coin-close_fee) <= 17*outlay < 20*(k*per_coin-close_fee)
        count += 1
        q = out['required']
        if q is None:
            assert 100*close_fee + 85*outlay >= cap100 and not both(10**15)
        else:
            assert type(q) is int and both(q) and not both(q-1)
        count += 1
    return count
