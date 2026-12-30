"""Fixed-principal deposit limits in signed whole lamports. No refund credit."""
from fractions import Fraction


def evaluate(c):
    p = c["principal"]
    debit = p * max(1, c["usdc"])
    proceeds = p * min(1, c["usdc"])
    unit = Fraction(c["sol"], 1000)
    # Opening requires 97*proceeds - 100*exit_cost > 85*entire_entry_debit.
    boundary = (97 * proceeds - 100 * c["exit"] * unit - 85 * debit) / (85 * unit)
    # ceil(boundary) - 1 excludes exact equality, including zero and negatives.
    max_open = (boundary.numerator - 1) // boundary.denominator - c["entry"]
    max_paid = (c["cap"] - debit) // unit - c["entry"]
    max_both = min(max_open, max_paid)
    # A negative maximum means even zero rent fails. Negative headroom alone
    # means the actual setup exceeds the joint limit by that many lamports.
    return dict(max_open=max_open, max_paid=max_paid, max_both=max_both,
                headroom=max_both - c["rent"])


def tests():
    """Use the forward dollar inequalities at both neighbors of each maximum."""
    cases = (
        # At 626,056 the opening margin is exactly zero, so only 626,055 fits.
        (499_998, 100, 1, 21_000, 626_056, 800_000),
        # At 450,000 the paid cap is exact and is allowed.
        (750_000, 100, 1, 50_000, 450_000, 800_000),
        (500_000, 60, 1, 21_000, 754_475, 820_000),
        (400_000, 600, 1, 50_000, 0, 800_000),
        (799_999, 75, Fraction(1001, 1000), 50_000, 0, 800_000),
        (620_017, Fraction(123_457, 2_000), Fraction(991, 1000), 21_000, 767_350, 820_000),
        (710_021, Fraction(184_999, 3_000), Fraction(101, 100), 50_000, 1_521_825, 800_000),
    )
    for index, (p, sol, rate, entry, rent, cap) in enumerate(cases):
        c = dict(principal=p, sol=Fraction(sol), usdc=Fraction(rate), entry=entry,
                 exit=50_000, rent=rent, cap=cap)
        result = evaluate(c)
        if index == 0 and (result["max_open"], result["headroom"]) != (626_055, -1):
            raise AssertionError("Strict opening equality admitted")
        if index == 1 and (result["max_paid"], result["headroom"]) != (450_000, 0):
            raise AssertionError("Inclusive paid equality rejected")
        if index == 3 and result["max_both"] >= 0:
            raise AssertionError("Negative opening capacity lost")
        if index == 4 and result["max_paid"] >= 0:
            raise AssertionError("Negative paid capacity lost")
        if result["headroom"] + rent != result["max_both"]:
            raise AssertionError((index, "wrong deposit deducted"))
        for key in ("max_open", "max_paid", "max_both"):
            if type(result[key]) is not int:
                raise AssertionError((index, key, "whole lamports required"))
            for extra in (0, 1):
                # Signed probes only test the algebra, never a negative payment.
                deposit = result[key] + extra
                principal = Fraction(p, 1_000_000)
                cost = max(principal, principal * rate) + Fraction(entry + deposit, 10**9) * sol
                mark = min(principal, principal * rate) * Fraction(97, 100)
                opening = mark - Fraction(50_000, 10**9) * sol > cost * Fraction(85, 100)
                paid = cost <= Fraction(cap, 1_000_000)
                passes = dict(max_open=opening, max_paid=paid, max_both=opening and paid)
                if passes[key] != (extra == 0):
                    raise AssertionError((index, key, deposit, "incorrect boundary"))
    return len(cases) * 3 * 2
