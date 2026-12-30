"""Compare the two calculations including every fixed rank set and exact comparison count."""
from pathlib import Path
import sys,json,hashlib
from decimal import Decimal as D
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
            for x,y in [('top','top'),('positions','combinations'),('target','target'),('average','mean'),('full','all_available'),('qualifying','at_least_goal'),('minimum','cheapest_order'),('floor','minimum'),('fee_difference','mean_minus_all')]:
                check(r[x],t[y])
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
    inputs=[P/'Results.json',P/'independent'/'Receipt.json',Path(__file__).resolve(),P/'Inputs.json']
    n=verify(*[json.loads(p.read_bytes()) for p in inputs[:2]])
    data=dict(fields=n,checked={p.relative_to(P).as_posix():sha(p) for p in inputs})
    output=P/'Agreement.json'
    if sys.argv[1:]==['save']:
        with output.open('xb')as out:out.write((json.dumps(data,indent=1)+'\n').encode())
    else:need(sys.argv[1:]==['check'],'save or check')
    need(json.loads(output.read_bytes())==data,'ledger differences')
    print(n,'matched',sha(output))
