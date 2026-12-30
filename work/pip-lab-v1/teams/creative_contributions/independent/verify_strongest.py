"""Cross-check final QQQ report; extend the same model to the calendar-year sensitivity."""
from strongest import HERE, P, quotes, simulate, describe, window, sha, D, TOL, ZERO, json, csv
from collections import defaultdict

F = P/'strongest'
outcomes = {}
checks = 0
maximum = ZERO

def match(x,y):
    global checks,maximum
    checks+=1
    if isinstance(x,str):
        assert x==y,(x,y)
    else:
        error=abs(D(x)-D(str(y)))
        maximum=max(maximum,error)
        assert error<TOL,(x,y)

if __name__=='__main__':
    data=quotes()
    orig=simulate(data,set())
    spans=[window(orig[i:i+12]) for i in range(103)]
    big=max(spans,key=lambda a:a['signed_gain'])
    cal=max((x for x in spans if x['start'].endswith('-01')),key=lambda a:a['signed_gain'])
    cases={'original':orig}
    for label,period in [('cash_calendar',cal),('cash_rolling',big)]:
        cases[label]=simulate(data,{m for m in data if period['start']<=m<=period['end']})
    reference=json.loads((F/'Result.json').read_text(),parse_float=D)
    from_lead=defaultdict(list)
    with (F/'Monthly.csv').open(encoding='ascii',newline='') as fin:
        for r in csv.DictReader(fin):
            from_lead[r['sensitivity']].append(r)
    for label,rows in cases.items():
        for entry,report in zip(rows,from_lead[label],strict=True):
            for col,source in [('opening','opening'),('month','month'),('target','target'),
                               ('gain','gain'),('ending','closing'),('earmarked','allocated'),
                               ('released','released'),('fees','fees'),('supplied','supplied'),
                               ('earned_spent','external_spent'),('cash_gap','gap_available'),
                               ('release_day','release_day'),('deposit','deposit')]:
                match(entry[col],report[source])
        outcomes[label]=describe(rows)
        remap={'deposit':'deposits','earned_spent':'external_spent','earmarked':'allocated',
               'allocation_gap':'allocated_shortfall','cash_gap':'available_shortfall','principal':'supplied',
               'ending':'final_cash','total_take_home':'total_earned','cash_available':'distributed_plus_external',
               'monthly_gain':'average_gain','spending_gain':'spending_phase_gain','opening_spending':'start_spending_cash',
               'full_releases_with_income':'full_available','earned_full_gap':'full_from_current','loss_months':'losing_months'}
        for field,value in outcomes[label].items():
            match(value,reference['cases'][label][remap.get(field,field)])
    for typ,span in [('calendar',cal),('rolling',big)]:
        record=reference['strongest'][typ]
        for col in ('start','end'):
            match(span[col],record[col])
        g=span['signed_gain']
        remain=outcomes['original']['gain']-g
        match(g,record['gain'])
        match(remain,record['rest_gain'])
        match(remain/114,record['rest_per_114'])
        match(remain/102,record['rest_per_102'])
        match(g/outcomes['original']['gain'],record['share'])
    with (HERE/'Rebuilt.csv').open(encoding='ascii',newline='') as f:
        existing=list(csv.DictReader(f))
    for label,start,cost in [('higher_costs','2017-01','stress'),('fresh_2021','2021-01','standard')]:
        [comp]=[r for r in existing if r['start']==start and r['cost']==cost and r['mode']=='hybrid'
                and r['strategy']=='qqq' and r['contribution']=='2000']
        for col in ('final_cash','gain','fees','allocated','full_allocations','full_available','pending',
                    'buys','sales','external_spent'):
            match(D(comp[col]),reference['cases'][label][col])
    report=dict(checks=checks,largest_difference=maximum,direct_cases=outcomes,
                inputs={str(f.name):sha(f) for f in (HERE/'strongest.py',HERE/'Strongest.json',HERE/'Rebuilt.csv',
                                         F/'Result.json',F/'Monthly.csv',HERE/'verify_strongest.py')})
    (HERE/'StrongestAgreement.json').write_text(json.dumps(report,indent=2,default=str)+'\n',encoding='ascii')
    print(checks,maximum)
