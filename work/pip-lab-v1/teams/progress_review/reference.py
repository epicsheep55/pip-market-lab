"""PIP-204 preflight. Read only the plan, generate the two interactive references."""
import calendar
import hashlib
import json
import sys
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from fractions import Fraction as F
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and __debug__
HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1] / 'progress_lab' / 'Plan.md'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
START, TARGET = 800, 1600

def ticket(cents):
    # Cash left outside the trade plus one sale, principal included once.
    after = START - cents + 2*cents
    gain_pct = F((TARGET-START)*100, cents)
    assert START-cents+cents*(1+gain_pct/100) == TARGET
    assert START < after == START+cents < TARGET
    return [cents, after, gain_pct.numerator, gain_pct.denominator,
            str((D(gain_pct.numerator)/gain_pct.denominator).quantize(D('.01'),rounding=ROUND_HALF_UP))]

def daily(days):
    # Bracket the positive Dth root of 2 at integer precision.
    unit = 10**20
    lo,hi = unit,2*unit
    target = 2*unit**days
    while hi-lo>1:
        mid = (lo+hi)//2
        if mid**days < target:
            lo = mid
        else:
            hi = mid
    assert lo**days < target < hi**days
    pct_lo,pct_hi = [D(x-unit)*100/unit for x in (lo,hi)]
    pct = 100*((D(2).ln()/days).exp()-1)
    assert pct_lo < pct < pct_hi
    rounded = pct.quantize(D('.01'),rounding=ROUND_HALF_UP)
    assert rounded == pct_lo.quantize(D('.01')) == pct_hi.quantize(D('.01'))
    hundredths = int(rounded*100)
    reaches = (10000+hundredths)**days >= 2*10000**days
    return dict(days=days, exact_pct=f'100*(2^(1/{days})-1)',lower_pct=str(pct_lo),upper_pct=str(pct_hi),
                approximate_pct=str(rounded),rounded_rate_reaches_target=reaches)

def reaches(amount,days,month):
    # Compare ((100+amount)/100)^(days*1600) to 2^48699.
    # Integer interval arithmetic rounds out at each multiply to avoid logarithms.
    scale=10**28
    def mul(x,y):
        return x[0]*y[0]//scale, (x[1]*y[1]+scale-1)//scale
    base = (scale*(100+amount)//100,)*2
    total = (scale,scale)
    power = days*month.denominator
    while power:
        if power&1:
            total=mul(total,base)
        power//=2
        if power:
            base=mul(base,base)
    target = scale << month.numerator
    assert total[1] < target or total[0] >= target
    return total[0] >= target

def monthly(pct,month):
    lo,hi=0,1
    while not reaches(pct,hi,month):
        lo,hi=hi,hi*2
    while hi-lo>1:
        mid=(hi+lo)//2
        if reaches(pct,mid,month):
            hi=mid
        else:
            lo=mid
    assert not reaches(pct,hi-1,month) and reaches(pct,hi,month)
    equivalent = D(month.numerator)/month.denominator
    rate = 1+D(pct)/100
    crossing = equivalent*D(2).ln()/rate.ln()
    before,after = [D(8)*rate**(d/equivalent) for d in (hi-1,hi)]
    assert hi-1 < crossing < hi and before < D(16) <= after
    return dict(net_monthly_pct=pct,first_whole_day=hi,estimated_crossing_days=f'{crossing:.9f}',
                previous_usd=f'{before:.9f}',first_usd=f'{after:.9f}')

def build():
    months = [calendar.monthrange(y,m)[1] for y in range(2000,2400) for m in range(1,13)]
    cycle = (date(2400,1,1)-date(2000,1,1)).days
    assert cycle==sum(months)==146097 and months.count(29)==97
    assert F(cycle,400)==F('365.2425')
    month = F(cycle,len(months))
    assert month==F('30.436875')
    with localcontext() as context:
        context.prec=65
        tickets = [ticket(n) for n in range(42,81)]
        assert len(tickets)==39 and tickets[20]==[62,862,40000,31,'1290.32']
        assert all(F(*a[2:4]) > F(*b[2:4]) for a,b in zip(tickets,tickets[1:]))
        days = [daily(n) for n in [3,7,30,90,365]]
        durations = [monthly(rate,month) for rate in (1,2,5)]
        assert [r['first_whole_day'] for r in durations]==[2121,1066,433]
    return dict(scope='PIP-204 interactive arithmetic only',plan_sha256=sha(PLAN),checker_sha256=sha(Path(__file__)),
        initial_cents=START,target_cents=TARGET,default_ticket_cents=62,frictionless_single_trade=True,
        ticket_columns=['stake_cents','after_double_cents','required_gain_pct_numerator','required_gain_pct_denominator','approximate_gain_pct'],
        tickets=tickets,net_whole_account_daily=days,
        nominal_calendar=dict(system='US Gregorian',cycle_years=400,cycle_days=cycle,leap_years=97,days_per_year='365.2425',
                              days_per_month='30.436875',month_fraction=[month.numerator,month.denominator]),
        net_whole_account_monthly=durations,
        checked=dict(ticket_balance_identities=len(tickets),daily_root_brackets=len(days),
                     whole_day_boundary_tests=2*len(durations),calendar_months=len(months)))

if __name__=='__main__':
    record=build()
    output=HERE/'Reference.json'
    data=(json.dumps(record,ensure_ascii=True,separators=(',',':'))+'\n').encode()
    if output.exists():
        assert output.read_bytes()==data, 'Preserve the original reference and investigate changed inputs.'
    else:
        output.write_bytes(data)
    print(output.name,sha(output),len(data),'bytes',record['checked'])
