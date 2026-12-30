from pathlib import Path
import csv, json
from collections import Counter
from decimal import Decimal as D
from datetime import datetime, timedelta
p=Path(__file__).resolve().parents[3]/'progress50'/'ideas'
def read(folder,name):
    with (p/f'round{folder}'/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def key(r): return r['window'],r['feed'],r['micro']
def dec(r,fields): return [D(r[k]) for k in fields.split()]
choices={r['decision']:r for r in read(47,'breadth/Choices')}
assert len(choices)==1948
dur=read(61,'Durations')
assert len(dur)==24
expected={
    24: (6600,1168,24,1268,6,678),
    48: (6600,1622,28,968,0,526),
    72: (6600,1808,28,884,4,420),
}
def valid(account,counters,ledger_size):
    if set(counters)-set('blank busy late close open bought'.split()): return False
    n=1948 if account['window']=='full' else 488
    return (sum(counters.values())==n and counters['bought']==ledger_size==int(account['sales'])
        and counters['open']==int(account['refused_open']) and counters['close']==int(account['refused_close'])
        and not account['problem'] and all(v==0 for v in dec(account,'missing unresolved outstanding_debit'))
        and D(account['cash'])==D(account['remaining_cash'])==8+D(account['gross'])-D(account['cost']))
for folder,hrs in [(47,24),(61,48),(59,72)]:
    a=read(folder,'Accounts')
    r=read(folder,'Reviews')
    s=read(folder,'Sales')
    total=Counter(x['status'] for x in r)
    assert tuple(total[x] for x in 'blank busy late close open bought'.split())==expected[hrs]
    if hrs==48:
        receipt=json.loads((p/'round61'/'critic'/'Receipt.json').read_text())
        assert [receipt['sizes'][name+'.csv'] for name in ('Accounts','Reviews','Sales')]==[len(a),len(r),len(s)]
        assert sum(x['window']=='restart' for x in s)==receipt['reuse']['repeated_bought']==78
    print(hrs,total,flush=True)
    assert len(a)==8 and len(set(map(key,a)))==8
    assert len(r)==9744 and len(s)==sum(int(y['sales']) for y in a)
    debits=[]
    principals=[]
    for row in a:
        k=key(row)
        w,feed,micro=k
        t,=[x for x in dur if key(x)==k and int(x['hours'])==hrs]
        rr=[x for x in r if key(x)==k]
        ss=[x for x in s if key(x)==k]
        counts=Counter(x['status'] for x in rr)
        assert len(rr)==(1948 if w=='full' else 488)
        assert len(set(x['decision'] for x in rr))==len(rr)
        assert all(x['symbol']==choices[x['decision']][feed] for x in rr)
        assert all((x['status']=='blank')==(not x['symbol']) for x in rr)
        assert len(ss)==int(row['sales'])==int(t['sales'])==counts['bought']
        assert [(x['decision'],x['symbol']) for x in rr if x['status']=='bought']==[(x['decision'],x['symbol']) for x in ss]
        assert valid(row,counts,len(ss))
        # Only positive, in-memory perturbations to one account's reported data.
        assert not valid(row,counts,len(ss)-1)
        assert not valid(row,counts+Counter(blank=1),len(ss))
        for name,value in [('missing','1'),('unresolved','1'),('outstanding_debit','0.000001'),
                           ('cash',str(D(row['cash'])+D('.000001')))]:
            assert not valid(row|{name:value},counts,len(ss))
        cash=D('8')
        gross=turnover=credit_total=0
        prev=''
        fee=D(micro)/1000000
        for x in ss:
            units,buy,sell,debit,credit,net,gain,settled,cap=dec(x,'units buy sell debit credit net gross settled cap')
            assert prev<x['decision']<x['entry']<=x['exit']<'2026-12-01T00:00Z'
            prev=x['exit']
            assert datetime.fromisoformat(x['entry'])==datetime.fromisoformat(x['decision'])+timedelta(hours=1)
            assert units>0 and buy>0 and sell>0
            principal=units*buy
            assert principal>=D('.42') and debit<=cap==min(D('.62'),cash/10)
            assert debit==principal*D('1.001')+fee
            assert credit==units*sell*D('.999')-fee
            assert net==credit-debit and cash+net==settled
            cash=settled
            gross+=gain
            turnover+=debit
            credit_total+=credit
            debits.append(debit)
            principals.append(principal)
        assert cash==D(row['remaining_cash'])==D(row['cash'])==D(t['cash'])==8+credit_total-turnover
        assert turnover==D(t['debit']) and gross==D(t['gross'])==D(row['gross'])
        assert D(t['cost'])==D(row['cost'])==D(t['fixed'])+D(t['other_cost'])==gross-D(t['net'])==gross+8-cash
        assert D(t['fixed'])==2*len(ss)*fee

    print('principal/debit ranges',min(principals),max(principals),min(debits),max(debits),flush=True)

print('24 cases reconciled. Each of six disproof checks rejected in every case.')
