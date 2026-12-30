"""Compare both deadline clocks using a separate fractional-share simulation."""
from collections import defaultdict
from arithmetic import BILL, CALENDAR, total
from basket import BRIDGE, HOME, Z, table
from compare import Check
from rebuild import seal, timing_scenarios

FOLDER = BRIDGE / 'timing'
FIELDS = ('start','strategy','cost','contribution','deadline','refill','absent','first_absent')


def load(name, fields):
    result = {}
    for row in table(FOLDER/name):
        key = tuple(row[k] for k in fields)
        assert key not in result
        result[key] = row
    return result


def compare():
    seal()
    check = Check()
    cases = load('Cases.csv',FIELDS)
    traces = load('Traces.csv',FIELDS+('n',))
    origins = load('Funding.csv',FIELDS[:4]+('n',))
    windows = load('Windows.csv',FIELDS[:-1])
    by_group = defaultdict(list)
    sampled = set()
    total_months = opening = opening_failures = 0
    for params,h in timing_scenarios():
        start,strategy,cost,pay,deadline,refill,absent,index = params
        late = deadline=='month-end'
        spend = h[60:]
        total_months += len(spend)
        if not late:
            opening += 1
            opening_failures += spend[1]['gap']>0
            assert spend[1]['paid'] <= spend[0]['income']
        missing = spend[index-1]['month'] if index else ''
        key = (start,strategy,cost,str(pay),'month_end' if late else 'opening',str(refill),str(absent),missing)
        actual = cases.pop(key)
        tail = h[-1]
        a = dict(bills=len(spend),complete=sum(r['paid']==BILL for r in spend),
                 first_short=next((r['month'] for r in spend if r['gap']),''),
                 first_paid=spend[0]['paid'],second_paid=spend[1]['paid'],final_paid=tail['paid'],
                 gap=total(spend,'gap'),paid=total(spend,'paid'),supplied=tail['supplied'],
                 income=total(spend,'income'),initial_reserve=h[59]['carry'],switch_wealth=h[59]['assets'],
                 gains_saving=total(h[:60],'gain'),gains_spending=total(spend,'gain'),fees=total(h,'fees'),
                 allocated_spending=total(spend,'allocated'),released_spending=total(spend,'released'),
                 portfolio=tail['closing'],carry=tail['carry'],pending=tail['pending'],wealth=tail['assets'],
                 wealth_change=tail['assets']-h[59]['assets'],
                 month_end_capital_gap=max(Z,max(r['supplied']-r['closing'] for r in h)),
                 capital_intact=int(tail['closing']>=tail['supplied']),
                 target_restocked=int(tail['carry'] + tail['pending']>=refill),
                 wealth_intact=int(tail['assets']>=h[59]['assets']),first_absent=missing)
        check.check('cases',key,actual,a,FIELDS)
        by_group[key[:-1]].append(a)
        if key+('61',) in traces:
            sampled.add(key)
            for r in spend:
                k = key+(str(r['n']),)
                actual = traces.pop(k)
                days = CALENDAR[r['month']]
                trace = r | dict(due=days[-1 if late else 0][0], opening_portfolio=r['opening'],
                                 opening_household=r['carry_in'], income_day=days[-1][0] if r['income'] else '',
                                 available_at_due=r['carry_in']+((r['income']+r['released']) if late else 0),
                                 closing_portfolio=r['closing'])
                check.check('traces',k,actual,trace,FIELDS)
        if absent==0 and late and refill==4000:
            for r in h[:60]:
                k = key[:4]+(str(r['n']),)
                check.check('origins',k,origins.pop(k),r|dict(household=r['carry']),FIELDS[:4])
    for key,rows in by_group.items():
        steady = by_group[key[:-1]+('0',)][0]
        worst = max(rows,key=lambda r:r['gap'])
        assert key+(worst['first_absent'],) in sampled
        a = dict(placements=len(rows),all_paid=sum(r['gap']==0 for r in rows),
                 any_miss=sum(r['gap']>0 for r in rows),
                 gap_increased=sum(r['gap']>steady['gap'] for r in rows),
                 gap_decreased=sum(r['gap']<steady['gap'] for r in rows),
                 worst_start=worst['first_absent'],worst_gap=worst['gap'],
                 best_gap=min(r['gap'] for r in rows),min_complete=min(r['complete'] for r in rows),
                 max_complete=max(r['complete'] for r in rows),steady_gap=steady['gap'],
                 steady_complete=steady['complete'],steady_miss=steady['first_short'],
                 steady_first_paid=steady['first_paid'],steady_second_paid=steady['second_paid'],
                 steady_carry=steady['carry'],steady_pending=steady['pending'])
        check.check('windows',key,windows.pop(key),a,FIELDS[:-1])
    assert not any((windows,traces,cases,origins))
    assert check.rows=={'cases':11568,'windows':624,'traces':19872,'origins':3600}
    assert opening==opening_failures==5784 and total_months==569376
    refs = [FOLDER/n for n in ('Cases.csv','Traces.csv','Funding.csv','Windows.csv')]
    check.finish('TimingAgreement.json',refs+[HOME/'Seal.json',HOME/'check_timing.py',HOME/'compare.py'],
                 dict(opening=opening,opening_second_misses=opening_failures,spending_months=total_months))


if __name__=='__main__':
    compare()
