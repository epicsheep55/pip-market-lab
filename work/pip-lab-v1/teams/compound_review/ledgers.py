"""Separate historical check for PIP-207. Reprice each observation and recalculate omissions."""
import csv,datetime as dt,hashlib,io,json,sys
from pathlib import Path
assert sys.version_info[:2]==(3,12) and __debug__
HERE=Path(__file__).resolve().parent
SOURCES={}
def read(item):
    f=HERE.parent/item
    assert f.resolve().is_relative_to(HERE.parent)
    raw=f.read_bytes()
    SOURCES[item]=hashlib.sha256(raw).hexdigest()
    if item.endswith('.csv'):
        return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    return json.loads(raw)
START,TICKET=40_000_000_000,3_100_000_000
FEES={'lower':(1_000,310),'standard':(2_000,3_100),'higher':(5_000,6_200)}
CLOCK=[f'{2025+(7+i)//12}-{1+(7+i)%12:02d}' for i in range(16)]
def month(t):
    return dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%Y-%m')
def value(p,ratio,rate):
    q,f=FEES[rate]
    # The frozen study uses binary64 multiplication before flooring. All factors are positive.
    move=float.fromhex(ratio)
    multiplier=(1_000_000-q)/1_000_000
    gross=int(p*move)-p
    credit=int((p*(multiplier**2))*move)-f
    debit=p+f
    return dict(gross=gross,debit=debit,credit=credit,net=credit-debit)
def replay(events,kind,rate,removed=None):
    equity=START
    positions=[]
    for e in events:
        if e['decision']==removed:continue
        stake=TICKET if kind=='flat' else (equity*31//4_000_000)*10_000
        assert stake>0 and stake+2*FEES[rate][1]<=equity//10
        if kind=='flat':assert stake+2*FEES[rate][1]<=4_100_000_000
        z=value(stake,e['ratio_hex'],rate)
        positions.append(dict(**e,opening=equity,principal=stake,**z,end=equity+z['net']))
        equity+=z['net']
    return positions
def rollup(events):
    rows=[]
    settled=cash=START
    for m in CLOCK:
        buys=[e for e in events if month(e['entry'])==m]
        sales=[e for e in events if month(e['sale'])==m]
        debits=sum(t['debit'] for t in buys)
        credits=sum(t['credit'] for t in sales)
        net=sum(t['net'] for t in sales)
        cash+=credits-debits
        held=sum(e['debit'] for e in events if month(e['entry'])<=m<month(e['sale']))
        assert settled+net==cash+held
        rows.append(dict(month=m,opening=settled,end=settled+net,buys=len(buys),n=len(sales),net=net,
                         debits=debits,credits=credits,cash_end=cash,open_cost=held))
        settled+=net
    return rows
def account(positions,monthly,kind,fee,sol):
    selected=[p for p in positions if month(p['sale'])<=monthly[-1]['month']]
    change=sum(p['net'] for p in selected)
    debits=sum(p['debit'] for p in selected)
    credits=sum(p['credit'] for p in selected)
    assert change==credits-debits==sum(t['net'] for t in monthly)
    peak,draw=START,0
    for sale in selected:
        peak=max(peak,sale['end'])
        draw=max(draw,peak-sale['end'])
    top=max(selected,key=lambda r:r['net'])
    assert top['net']>0
    reduced=replay([{k:r[k] for k in ('decision','symbol','entry','sale','reason','ratio_hex')} for r in selected],
                   kind,fee,top['decision'])
    assert len(reduced)==len(selected)-1
    without=sum(e['net'] for e in reduced)
    if kind=='flat':assert without==change-top['net']
    gross=sum(p['gross'] for p in selected)
    fixed=len(selected)*2*FEES[fee][1]
    return dict(n=len(selected),wins=sum(x['net']>0 for x in selected),stops=sum(x['reason']=='stop' for x in selected),
                gross=gross,fixed=fixed,proportional=gross-change-fixed,debits=debits,credits=credits,draw=draw,
                minimum=min(x['principal']for x in selected),maximum=max(x['principal'] for x in selected),first_block=None,
                net=change,end=START+change,sol=sol,best=top['net'],best_decision=top['decision'],no_best_net=without,
                no_best_n=len(reduced),no_best_block=None,four=sum(t['net']>=4_000_000_000 for t in monthly),
                ten=sum(t['net']>=10_000_000_000 for t in monthly),negative=sum(t['net']<0 for t in monthly),
                positive=sum(t['net']>0 for t in monthly))
def build():
    controls=read('moving_policy/Details.json')['flat|standard']
    out={}
    for name,source in [('mix','moving_size'),('selection','moving_policy')]:
        tape=read(source+'/Sales.csv')
        recorded=read(source+'/Paths.json')
        events=[{k:int(row[k]) if k in ('decision','entry','sale') else row[k] for k in
                  ('decision','symbol','entry','sale','reason','ratio_hex')} for row in tape if row['case']=='flat' and row['rate']=='standard']
        assert all(e['decision']<e['entry']<=e['sale'] for e in events)
        assert all(u['sale']<v['entry'] for u,v in zip(events,events[1:]))
        out[name]={}
        for fee in FEES:
            for kind in ('flat','moving'):
                key=kind+'|'+fee
                positions=replay(events,kind,fee)
                monthly=rollup(positions)
                record=recorded[key]
                assert monthly==record['monthly']
                assert len(positions)==len(record['trades'])
                for row,log in zip(positions,record['trades']):
                    assert [row[k] for k in ('decision','symbol','entry','sale','reason','ratio_hex','opening',
                           'principal','debit','credit','gross','net','end')]==log
                result=out[name][key]=dict(monthly=monthly)
                for period,count in [('year',12),('full',16)]:
                    control=controls[period]['control']
                    assert control['entry']==1754010000 and control['sale']==(1785538800 if count==12 else 1796079600)
                    ratio=control['closing']/control['opening']
                    assert ratio.hex()==control['ratio_hex']
                    sol=value(TICKET,ratio.hex(),fee)['net']
                    expected=account(positions,monthly[:count],kind,fee,sol)
                    assert expected==record[period],(name,key,period,[k for k in expected if expected[k]!=record[period][k]])
                    result[period]=expected
    return out
records=build()
receipt=dict(inputs=SOURCES,checker=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),records=records,
             units='Microdollars. One opening balance per full simulation. The first 12 months are a prefix.',
             monthly_rows=sum(len(a['monthly'])for b in records.values() for a in b.values()),
             price_rows=sum(a['full']['n']for b in records.values() for a in b.values()))
target=HERE/'Ledgers.json'
blob=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
if target.exists():assert target.read_bytes()==blob
else:target.write_bytes(blob)
print(hashlib.sha256(blob).hexdigest(),receipt['monthly_rows'],receipt['price_rows'])
