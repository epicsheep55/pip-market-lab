"""Signed whole-lamport limits before any gross return is specified.

The separate 95% return constraint cannot be inferred from these bounds.
Rent and entry charge draw on the same total. Their maxima are alternatives.
"""
from fractions import Fraction


def evaluate(c):
    for name in ("principal", "cap", "floor", "rent", "entry", "exit"):
        if type(c.get(name)) is not int or c[name] < 0:
            raise ValueError("Expected a nonnegative integer " + name)
    for name in ("sol", "usdc"):
        if type(c.get(name)) is not Fraction or c[name] <= 0:
            raise ValueError("Expected a positive rational rate for " + name)
    unit = c["sol"] / 1_000
    paid = c["principal"] * max(1, c["usdc"])
    valued = c["principal"] * min(1, c["usdc"])
    if valued < c["floor"]:
        raise ValueError("Principal below the conservative value floor")

    # T = R + E. Cash permits equality. The mark requires
    # 85*T*L < 97*PV - 100*X*L - 85*D. For a rational upper boundary
    # a/b with b positive, b*T < a is equivalent to b*T <= a - 1.
    cash = (c["cap"] - paid) // unit
    boundary = (97 * valued - 100 * c["exit"] * unit - 85 * paid) / (85 * unit)
    opening = (boundary.numerator - 1) // boundary.denominator
    joint = min(cash, opening)
    spent = c["rent"] + c["entry"]
    return dict(cash_total=cash, open_total=opening, joint_total=joint,
                cash_room=cash - spent, open_room=opening - spent,
                joint_room=joint - spent, rent_max=joint - c["entry"],
                entry_max=joint - c["rent"])


def tests():
    """Check neighboring integers with forward dollar arithmetic on synthetic data."""
    sample = dict(principal=500_015, cap=620_000, floor=420_000, entry=50_000,
                  exit=50_000, rent=597_080, sol=Fraction(100), usdc=Fraction(1))
    cases = (
        sample,
        dict(sample, principal=600_000, rent=150_000),
        dict(sample, principal=420_000, rent=0, entry=21_000),
        dict(sample, principal=500_000, sol=Fraction(1200), rent=0),
        dict(sample, principal=500_000, usdc=Fraction(5, 4)),
        dict(sample, sol=Fraction(7001, 99), usdc=Fraction(999, 1000)),
        dict(sample, sol=Fraction(22229, 217), usdc=Fraction(1001, 1000), entry=21_000),
    )
    probes = 0
    for i, c in enumerate(cases):
        out = evaluate(c)
        assert all(type(v) is int for v in out.values())
        if i == 0:
            # At 647080 lamports the mark and required mark coincide.
            assert out["open_total"] == 647_079 and out["joint_room"] == -1
        if i == 1:
            assert out["cash_total"] == 200_000 and out["joint_room"] == 0
        if i == 3:
            assert out["open_total"] == -1  # equality even at zero outlay
        if i == 4:
            assert out["cash_total"] == -50_000

        dollars = Fraction(c["principal"], 1_000_000)
        converted = dollars * c["usdc"]
        mark = min(dollars, converted) * Fraction(97, 100)
        sale_allowance = Fraction(c["exit"], 10**9) * c["sol"]
        for kind in ("cash", "open", "joint"):
            total = out[kind + "_total"]
            assert out[kind + "_room"] == total - c["rent"] - c["entry"]
            for shift in (-1, 0, 1):
                # Negative probes verify an algebraic shortfall only.
                expense = Fraction(total + shift, 10**9) * c["sol"]
                debit = max(dollars, converted) + expense
                cash = debit <= Fraction(c["cap"], 1_000_000)
                opening = mark - sale_allowance > debit * Fraction(85, 100)
                actual = dict(cash=cash, open=opening, joint=cash and opening)[kind]
                assert actual is (shift <= 0), (i, kind, shift)
                probes += 1
        assert out["entry_max"] + c["rent"] == out["joint_total"]
        assert out["rent_max"] + c["entry"] == out["joint_total"]
    return probes
