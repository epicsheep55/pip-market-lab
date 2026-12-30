"""PIP-332. Synthetic marked, non-reference planner. No SOL price observations.

With SOL quoted in integer cents C, the 50,000-lamport allowance is C/2
millionths of a dollar before rounding, or 100*ceil(C/200) per leg after.
At par with minimum Y, principal I, and k fee quanta per leg, 4000*k
must not exceed 20*Y - 19*I. The last permitted SOL mark is exactly 2*k
dollars, subject to the planner's distinct fee-range and mark checks.
"""
from decimal import Decimal, ROUND_CEILING
from fractions import Fraction
import json
from pathlib import Path
import runpy


A = runpy.run_path(str(Path(__file__).resolve().with_name("audit.py")))


def gas(cents):
    assert 1 <= cents <= 10_000_000
    integer = 100*((cents+199)//200)
    source_style = (Decimal(cents)/100*Decimal("0.00005")).quantize(
        Decimal(".0001"),rounding=ROUND_CEILING)
    assert integer == source_style*1_000_000
    return integer


def boundary(i,y):
    steps = (20*y-19*i)//4000
    assert 1 <= steps < 1000
    price = 200*steps
    margins = []
    for d in (-1,0,1):
        g = gas(price+d)
        assert g == 100*(steps+(d==1))
        margin = y - 2*g - Fraction(19*i,20)
        assert margin.denominator == 1
        assert A["clear"](i,y,g) == (margin>=0) == (d<=0)
        margins.append(int(margin))
    # Generic order quotes use par. Rate endpoint tests are independent proof
    # inputs for a bound conversion mark, with the same amounts and fees.
    losses = {}
    for rate in (Fraction(995,1000),Fraction(1005,1000)):
        net = min(1,rate)*y - 2*gas(price)
        debit = max(1,rate)*i
        loss = (Fraction(19,20)*debit-net)*1000
        assert loss.denominator==1 and loss>0
        assert not A["clear"](i,y,gas(price),rate)
        losses[str(rate)] = int(loss)
    return dict(minimum=y,last_SOL_usd=price//100,fee_per_leg_micro=gas(price),
                par_margin_micro=margins,nonpar_shortfall_nano=losses)


def check():
    A["pins"]()
    planner = (A["ROOT"]/"agents/trade.py").read_text(encoding="utf-8")
    assert 'Decimal("0.00005") * Decimal(str(book["sol_price"]))' in planner
    assert 'cap_usd.quantize(Decimal(".0001"), rounding=ROUND_CEILING)' in planner
    rows = {}
    for i,expected in ((500000,(176,176,250,212)),(820000,(288,288,410,348))):
        # Fixed spot of two raw tokens per micro. Both first-leg roundings coincide.
        bought = A["threshold"](2*i,74)
        assert bought == A["threshold"](2*i,74,True) and bought%2 == 0
        nominal = bought//2
        floor = A["threshold"](nominal,74)
        ceil = A["threshold"](nominal,74,True)
        assert floor < Fraction(i)*Fraction(9926,10000)**2 < ceil
        assert A["common"](i,0)[-1] == i
        # For a coarse unit, a 1-atom nominal and minimum differ from the
        # ideal 0.9926 by <1. At a single spot, nominal resale cannot exceed I,
        # hence the highest possible 74-bps sale minimum is ceil(I*.9926).
        assert A["threshold"](1,74,True) == 1
        coarse = A["threshold"](i,74,True)
        assert coarse*10000 == i*9926
        outcomes = {kind:boundary(i,y) for kind,y in (
            ("74_floor",floor),("74_ceiling",ceil),("zero_erosion",i),("one_atom_74",coarse))}
        assert tuple(row["last_SOL_usd"] for row in outcomes.values()) == expected
        rows[str(i)] = outcomes
    return dict(rows=rows,edge_offsets_cents=[-1,0,1],par_checks=24,nonpar_checks=16,
                limit="Conditional planning arithmetic only. No current SOL mark, realized expense, rent or approval.",
                reference_only=False,real_observations=0,approval_granted=False)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
