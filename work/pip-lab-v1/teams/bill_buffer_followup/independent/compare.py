"""Independent calculation comparison, Python 3.12 -B."""
from exact import P,fmt,Q,all_paths,by_name,read,getrows,verify,dates,marks,names,sha,put,RATES,Counter,comparisons
L=P.parent
def verified():
    for x in ('Inputs.json','Code.json','Receipt.json'):
        verify(L,read(L/x)['files'])
verified()
ledgers,stops=all_paths()
assert read(P/'Independent.json')==by_name(stops)
assert read(P/'PriorChecks.json')==dict(comparisons(ledgers),synthetic_checks=6)
counts=Counter()

def check(label,actual,expected):
    assert set(actual)==set(expected), (label,set(actual)^set(expected))
    for field,value in expected.items():
        a=actual[field]
        if label=='reductions' and field in ('units_before','units_left','units_sold','fraction_sold'):
            assert abs(Q(a)-value)<Q(1,10**46), (label,actual['case'],actual['day'],field)
        elif isinstance(value,Q):
            assert a==fmt(value,14), (label,field,actual['case'],a,fmt(value,14))
        else:
            assert a==('' if value is None else str(value)), (label,field,actual['case'],a,value)
        counts[label+'_fields']+=1
    counts[label]+=1

def keystr(k):
    return '/'.join(map(str,k))

summaries={}
for (*path,year),s in stops.items():
    key=keystr(path)
    history=ledgers[tuple(path)]
    window=[r for r in history.values() if path[0]<=r['year']<=year]
    gain=sum(r['gain'] for r in window)
    last=window[-1]
    cols='deadline_count bills paid first_missed misses first_shortfall min_available min_day savings lowest_net lowest_day months_below_savings net_earned_during_spending from_earnings from_capital end closing_cash pending_sales final_claims settlement_date cash_at_settlement savings_change savings_restored all_paid_and_restored fees losing_months gain_months_at_least_bill worst_gain partial_tickets full_exit_tickets partial_below_25 remainder_below_25'.split()
    fields='count bills paid first misses gap minimum min_day opening low_net low_day below earned from_earnings capital net cash due claims settlement after change restored passed fees losses hits worst partial full under small_left'.split()
    summaries[key,year]=dict(case=key,end_year=year,separate_loss=fmt(max(-gain,0)),
            claims_after_settlement=fmt(last['net']-last['sell_cash_at_settlement']),
            **{k:s[f] for k,f in zip(cols,fields,strict=True)})
published=read(L/'Results.json')['cases']
assert len(published)==32
for r in getrows(L/'Cases.csv'):
    check('endpoints',r,summaries[r['case'],int(r['end_year'])])
assert {(r['case'],r['end_year']):r for r in published}==summaries
months={(keystr(path),d):row for path,h in ledgers.items() for d,row in h.items()}
for r in getrows(L/'Months.csv'):
    key,d=r['case'],r['day']
    item=months.pop((key,d))
    needed=8000-item['cash'] if item['sizing_mark'] else Q()
    expected=dict(case=key,planned_need=needed,partial_below_25=item['under'],remainder_below_25=item['small_left'],
        paid=Q(item['paid']),reserve=Q(item['reserve']) if item['reserve']!='' else '',
        dividends=item['dividends']+item['prior_income'])
    expected.update({f:item[f] for f in 'day spending cash_before_bill cash claims sizing_mark fraction_sold sales due settlement gross_holding reserved_exit_fee fees net gain'.split()})
    check('months',r,expected)
assert not months
print(counts)
resets={}
trades={}
for path,h in ledgers.items():
    key=keystr(path)
    start,omit,cost,mode=path
    for year in range(2016,2026):
        p=dates[year]
        first=h[p[1]]
        prior=h.get(p[0],dict(cash=Q(40000),due=Q(),claims=Q(),settlement=''))
        f=first['prior_income']
        resets[key,year]=dict(case=key,year=year,convention=first['timing'],allocation=first['allocation'],
            execution=first['buy_day'],previous_cash=prior['cash'],previous_sale=prior['due'],
            previous_settlement=prior['settlement'],eligible_dividend=f,unpaid_claims=prior['claims']-f,
            budget=first['budget'],reserved=Q(first['reserve']),bought=first['buys'],notional_per_name=first['purchase'],
            entry_fees=first['buy_fee'],uncommitted_cash=first['budget']-first['committed'])
        q=first['purchase']
        for m in range(1,13):
            row=h[p[m]]
            fraction=row['fraction_sold']
            if not fraction:
                continue
            for sym in names[year].values():
                if sym==omit:
                    continue
                before=q/marks[year,sym,int(first['timing']=='J')]
                sold=before*fraction
                gross=sold*marks[year,sym,m]
                fee=1+gross*RATES[cost]
                trades[key,p[m],sym]=dict(case=key,day=p[m],ticker=sym,sizing_mark=row['sizing_mark'],
                    units_before=before,units_sold=sold,fraction_sold=fraction,units_left=before-sold,
                    gross=gross,fee=fee,net=gross-fee,settlement=row['settlement'])
            q*=1-fraction
        assert q==0
for r in getrows(L/'Allocations.csv'):
    check('allocations',r,resets.pop((r['case'],int(r['year']))))
assert not resets
for r in getrows(L/'Reductions.csv'):
    check('reductions',r,trades.pop((r['case'],r['day'],r['ticker'])))
assert not trades
assert len(summaries)==counts['endpoints']==len({(r['case'],r['end_year']) for r in getrows(L/'Cases.csv')})
verified()
refs={x:sha(L/x) for x in ('Inputs.json','Code.json','Receipt.json','Cases.csv','Months.csv','Reductions.csv','Allocations.csv','Results.json')}
put('Match.json',dict(files=refs,verified=counts))
print(counts)
