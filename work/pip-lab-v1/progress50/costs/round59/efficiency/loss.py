"""Two signed loss rates for PIP-423. Positive consumes principal.

These calculations precede deposits and any hypothetical release. Only entry
and exit fees belong in the conservative loss and the 95% return floor.
"""
from fractions import Fraction
from math import ceil


def evaluate(c):
    p, back, entry, exit_fee = (c[k] for k in ("principal", "back", "entry", "exit"))
    u, sol = c["usdc"], c["sol"]
    if any(type(n) is not int or n < 0 for n in (p, back, entry, exit_fee)) or p == 0:
        raise ValueError("positive principal and known nonnegative amounts required")
    if any(type(rate) not in (int, Fraction) or rate <= 0 for rate in (u, sol)):
        raise ValueError("positive exact rates required")
    v = min(Fraction(u), Fraction(1))
    debit = p * max(Fraction(u), Fraction(1))
    fees = (entry + exit_fee) * Fraction(sol, 1000)
    token_loss_pct = Fraction(100 * (p - back), p)
    loss_pct = 100 * (debit + fees - back * v) / debit
    floor = Fraction(95, 100) * debit
    need95 = ceil((floor + fees) / v)
    passes95 = loss_pct <= 5
    assert (need95 - 1) * v - fees < floor <= need95 * v - fees
    assert passes95 == (back >= need95)
    return dict(token_loss_pct=token_loss_pct, loss_pct=loss_pct,
                passes95=passes95, need95=need95)


def tests() -> int:
    c = dict(principal=500000, back=481000, entry=50000, exit=50000,
             usdc=Fraction(1), sol=Fraction(60), rent=0)

    def case(**changes):
        return evaluate(dict(c, **changes))

    assert case() == dict(token_loss_pct=Fraction(19, 5), loss_pct=Fraction(5),
                          passes95=True, need95=481000)
    assert not case(back=480999)["passes95"]
    assert case(back=481001)["loss_pct"] == Fraction(24999, 5000)
    assert case(rent=900000) == case()
    assert case(entry=0)["need95"] == case(exit=0)["need95"] == 478000
    assert case(back=506000)["loss_pct"] == 0
    assert case(back=511000)["token_loss_pct"] == Fraction(-11, 5)
    assert case(back=511000)["loss_pct"] == -1
    cheap, dear = Fraction(99, 100), Fraction(101, 100)
    assert case(usdc=cheap, back=500000)["loss_pct"] == Fraction(11, 5)
    assert case(usdc=cheap)["need95"] == 485859
    assert not case(usdc=cheap, back=485858)["passes95"]
    assert case(usdc=cheap, back=485859)["passes95"]
    assert case(usdc=dear, back=500000)["loss_pct"] == Fraction(220, 101)
    assert case(usdc=dear)["need95"] == 485750
    assert case(usdc=dear, back=485750)["loss_pct"] == 5
    assert not case(usdc=dear, back=485749)["passes95"]
    assert case(usdc=dear)["token_loss_pct"] == case(usdc=cheap)["token_loss_pct"]
    invalid = [dict(back=None), dict(entry=True), dict(exit=-1), dict(sol=0),
               dict(usdc=None), dict(principal=0)]
    for changes in invalid:
        try:
            case(**changes)
        except ValueError:
            continue
        raise AssertionError("invalid amounts or rates accepted")
    return 17 + len(invalid)
