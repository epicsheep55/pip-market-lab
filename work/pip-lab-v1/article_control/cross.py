"""Compare the two calculations including every fixed rank set and exact comparison count."""
from pathlib import Path
import sys,json,hashlib
from decimal import Decimal as D,ROUND_HALF_UP
import csv
def subset_and_all_min(t,r,group):
    # The independent three-name threshold excludes the all-names comparison.
    fee=D("0.0005" if group=="standard" else "0.002")
    with (P.parent/'teams/december_three/Register.csv').open(encoding="utf-8-sig",newline="") as file:
        rows=list(csv.DictReader(file))
    low=D(t['cheapest_order'])
    balance=D(40000)
    for y in range(r['start'],r['finish']+1):
        rates=[1+D(k['pct'])/100 for k in rows if int(k['year'])==y]
        stake=(balance/len(rates)-1)/(1+fee)
        low=min(low,stake)
        balance=stake*sum(rates)*(1-fee)-len(rates)
    q=lambda x:str(x.quantize(D('.01'),rounding=ROUND_HALF_UP))
    need(q(balance)==t['all_available'],('all names',q(balance),t['all_available']))
    return q(low)
P=Path(__file__).resolve().parent
def need(a,x):
    if not a:raise ValueError(str(x))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(a,b):
    n=0
    def check(x,y):
        nonlocal n
        need(x==y,(x,y))
        n+=1
    check(a['promotion'],False)
    check(a['upper_half_all'],False)
    check(a['meets_every_target'],False)
    check(b['distinct_company_years'],46)
    check(b['unchanged_years'],[2016,2023])
    check(sorted(a['controls']),['higher','standard'])
    for group,rows in a['controls'].items():
        check([(r['start'],r['finish']) for r in rows],[(2016,2020),(2021,2025),(2016,2025)])
        for r in rows:
            t=b['results'][group+" "+str(r['start'])+"-"+str(r['finish'])]
            fx=t['fixed']
            for x,y in [('top','top'),('positions','combinations'),('target','target'),('average','mean'),('full','all_available'),('qualifying','at_least_goal'),('floor','minimum'),('fee_difference','mean_minus_all')]:
                check(r[x],t[y])
            check(r['minimum'],subset_and_all_min(t,r,group))
            check(r['median'],t['quartile_pairs']['50']['midpoint'])
            for s,c in [('hurdle','vs_goal'),('others','vs_top')]:
                for x in ['below','above','at']:
                    check(r[s][x],t[c]['equal'if x=='at'else x])
            check(r['fixed_middle'],fx['median'])
            check(r['fixed_hits'],fx['at_least_goal'])
            check(r['fixed_place'],1+fx['above'])
            for k,v in r['fixed_results'].items():check(v,fx['usd_by_ranks'][k])
            check(r['above_middle'],D(t['top'])>max(D(fx['median']),D(r['median'])))
            check(r['passed'],D(t['top'])>=t['target'])
    return n

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode,'environment')
    inputs=[P/'Results.json',P/'independent'/'Receipt.json',Path(__file__).resolve(),P/'Inputs.json',P/'cross_attempt1.py']
    n=verify(*[json.loads(p.read_bytes()) for p in inputs[:2]])
    data=dict(fields=n,checked={p.relative_to(P).as_posix():sha(p) for p in inputs})
    output=P/'Agreement.json'
    if sys.argv[1:]==['save']:
        with output.open('xb')as out:out.write((json.dumps(data,indent=1)+'\n').encode())
    else:need(sys.argv[1:]==['check'],'save or check')
    need(json.loads(output.read_bytes())==data,'ledger differences')
    print(n,'matched',sha(output))
