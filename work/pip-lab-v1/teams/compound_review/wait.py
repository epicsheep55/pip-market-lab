"""PIP-207. First $4,000 monthly gain after retaining every prior gain. Pure arithmetic."""
import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from fractions import Fraction as F
from pathlib import Path

assert sys.version_info[:2]==(3,12) and __debug__
START,GOAL=40_000,4_000
HERE=Path(__file__).resolve().parent

def usd(value):
    value=F(value)
    exact=D(value.numerator)/value.denominator
    return str(exact.quantize(D('0.01'),rounding=ROUND_HALF_UP))

def check(bps):
    r=F(bps,10000)
    threshold=GOAL/r
    assert threshold.denominator==1
    opening=F(START)
    n=0
    while opening*r<GOAL:
        prior=opening
        opening+=opening*r
        n+=1
    assert opening==START*(1+r)**n and prior==START*(1+r)**(n-1)
    assert prior<threshold<=opening
    assert prior*r<GOAL<=opening*r
    assert prior+prior*r==opening
    assert opening*(1+r)-GOAL>=opening
    factor=1+D(bps)/10000
    time=(D(threshold.numerator)/START).ln()/factor.ln()
    assert n-1<time<n
    return dict(rate_basis_points=bps,monthly_percentage=str(D(bps)/100),
                required_opening_usd=int(threshold),initial_capital_gap_usd=int(threshold)-START,
                first_month_gain_usd=usd(START*r),initial_gain_gap_usd=usd(GOAL-START*r),
                full_months_before_first_qualifying_month=n,first_qualifying_month=n+1,
                prior_open_usd=usd(prior),prior_gain_usd=usd(prior*r),
                prior_capital_gap_usd=usd(threshold-prior),prior_gain_gap_usd=usd(GOAL-prior*r),
                qualifying_open_usd=usd(opening),qualifying_capital_above_floor_usd=usd(opening-threshold),
                qualifying_gain_usd=usd(opening*r),qualifying_gain_above_floor_usd=usd(opening*r-GOAL),
                qualifying_close_before_withdrawal_usd=usd(opening*(1+r)),
                hypothetical_balance_after_one_4000_draw_usd=usd(opening*(1+r)-GOAL))

with localcontext() as ctx:
    ctx.prec=65
    rows=[check(bp) for bp in [50,100,200,500]]
    assert [r['first_qualifying_month'] for r in rows]==[602,233,83,16]
receipt=dict(start_usd=START,desired_net_in_one_month_usd=GOAL,
    labels=dict(elapsed='Full months reinvested before the first qualifying month',
                ordinal='First month whose gain reaches $4,000',
                opening='Minimum balance at the start of that month'),
    assumptions='Constant net monthly rates. No deposits or withdrawals during accumulation. Whole-month gains credited at month end. Hypothetical only.',
    method='Fractional recurrence and exact powers, cross-checked against logarithms. Only displayed dollars rounded.',
    rate_examples=rows,checker_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
output=HERE/'Wait.json'
payload=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
if output.exists():
    assert output.read_bytes()==payload
else:
    output.write_bytes(payload)
print(hashlib.sha256(payload).hexdigest())
for r in rows:
    print(*(r[key] for key in ['monthly_percentage','required_opening_usd','prior_open_usd','prior_capital_gap_usd',
        'prior_gain_usd','qualifying_open_usd','qualifying_gain_usd','first_qualifying_month']))
