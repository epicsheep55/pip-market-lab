"""Independent arithmetic matched to lead data. Ties require exact equality."""
from review import all_cases, original_checks, load_inputs, getrows, Q, fmt, save, digest, read, RATES, HERE, BILL
from collections import Counter
P = HERE.parent
cases = all_cases()
assert original_checks(cases)==read(HERE/'PriorChecks.json')
assert {'/'.join(map(str,k)):v[0] for k,v in cases.items()}==read(HERE/'Independent.json')
data={f"{y}/{o}/{c}/"+dict(two='two_lag',previous='one_lag',current='one_close')[p]:v for (y,o,c,p),v in cases.items()}
days,_,factors,_,settles=load_inputs()
counts=Counter()
ties={}
printed=read(P/'Results.json')['cases']
if isinstance(printed,list):printed={r['case']:r for r in printed}
assert set(printed)==set(data)
for row in getrows(P/'Cases.csv'):
    k=row['case']
    s,m,t=data[k]
    y=int(k[:4])
    v={d:r for d,r in m.items() if int(d[:4])>=y}
    assert row=={f:'' if x is None else str(x) for f,x in printed[k].items()}
    low=min(r['cash_before_bill'] for r in v.values())
    assert v[row['min_day']]['cash_before_bill']==low
    if row['min_day']!=s['low_day']:
        ties[k]=dict(first=s['low_day'],published=row['min_day'],exact_minimum=fmt(low),tie_count=sum(r['cash_before_bill']==low for r in v.values()))
    fields='deadline_count bills paid misses unpaid_bills_usd first_missed first_shortfall min_available savings net_earned_during_spending from_earnings from_capital separate_loss retained_gains end closing_cash pending_sales final_claims savings_change savings_restored all_paid_and_restored fees partial_sale_tickets full_exit_tickets partial_sale_tickets_below_25 partial_sale_batches_short'.split()
    own='owed bills paid misses unpaid first gap minimum saved earned from_gains from_savings losses retained end cash sale_due claims change restored passed fees partial completed subminimum partial_short'.split()
    expected={f:s[sku] for f,sku in zip(fields,own,strict=True)}
    expected.update(case=k,min_day=row['min_day'],savings_unpaid_claims=fmt(m[days[y][0]]['claims']),final_settlement=list(m.values())[-1]['settlement'] or None,
      remainders_below_25=sum(0<(r['held']-r['units'])*factors[int(d[:4]),sym,int(d[5:7])]<25 for (d,sym),r in t.items()),
      gain_months_at_least_bill=sum(r['gain']>=BILL for r in v.values()),losing_months=sum(r['gain']<0 for r in v.values()),worst_gain=fmt(min(r['gain'] for r in v.values())))
    assert expected==printed[k],(k,[(f,x,printed[k][f]) for f,x in expected.items() if printed[k][f]!=x])
    counts['case_fields']+=len(row)
    counts['cases']+=1
print(counts,ties)
def check(row,expected,name):
    assert set(row)==set(expected)
    for f,x in expected.items():
        a=row[f]
        if name=='tickets' and f in ['units_before','units_sold','share_of_original','fraction_sold','units_left']:
            assert abs(Q(a)-x)<Q(1,10**36),(name,k,d,f)
        elif isinstance(x,Q):
            assert a==fmt(x,14),(name,k,d,f,a,fmt(x,14))
        else:
            assert a==str(x),(name,k,d,f,a,x)
        counts[name+'_fields']+=1
    counts[name]+=1
pending={(k,d) for k,(_,m,_) in data.items() for d in m}
for row in getrows(P/'Months.csv'):
    k,d=row['case'],row['day']
    pending.remove((k,d))
    y,mo=int(d[:4]),int(d[5:7])
    m=data[k][1]
    r=m[d]
    reserve=''
    if mo==1:
        prev=m.get(days[y][0],dict(cash=40000,receivable=0))
        reserve=Q(min(r['target'],((prev['cash']+prev['receivable'])//BILL)*BILL))
    need=r['target']-r['cash'] if r['sizing_mark'] else Q()
    expected=dict(case=k,day=d,spending=int(y>=int(k[:4])),reserve=reserve,planned_need=need,due=r['receivable'],paid=Q(r['paid']))
    expected.update({f:r[f] for f in 'cash_before_bill cash claims dividends sizing_mark fraction_sold sales settlement gross_holding reserved_exit_fee fees net gain'.split()})
    check(row,expected,'months')
assert not pending
pending={(k,d,sym) for k,(_,_,orders) in data.items() for d,sym in orders}
for row in getrows(P/'Reductions.csv'):
    k,d,sym=row['case'],row['day'],row['ticker']
    pending.remove((k,d,sym))
    _,m,t=data[k]
    tr=t[d,sym]
    gross=tr['units']*factors[int(d[:4]),sym,int(d[5:7])]
    fee=1+gross*RATES[k.split('/')[2]]
    expected=dict(case=k,day=d,ticker=sym,sizing_mark=m[d]['sizing_mark'],units_before=tr['held'],units_sold=tr['units'],
        share_of_original=tr['original'],fraction_sold=tr['fraction'],units_left=tr['held']-tr['units'],gross=gross,fee=fee,net=gross-fee,settlement=settles[d])
    check(row,expected,'tickets')
assert not pending
for name in ('Code.json','Inputs.json','Receipt.json'):
    for path,sha in read(P/name)['files'].items():
        assert digest(P/path)==sha,path
refs={n:digest(P/n) for n in ('Code.json','Inputs.json','Receipt.json','Results.json','Months.csv','Reductions.csv','Cases.csv')}
save('Match.json',dict(files=refs,checks=counts,tied_minima_with_nonfirst_date=ties))
print(counts)
