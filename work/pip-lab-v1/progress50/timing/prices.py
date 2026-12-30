"""Supply matched hours from the common dated ledger. Value a new lot only for missing keys."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from slots import *
CALENDAR='b63748816189f5563a896dbc0105b6f12a7e524372ddf3bebcb6b8347ef3d4eb'
def inputs():
    assert hashed(ROOT/'Calendar.json')==CALENDAR
    info=data(ROOT/'Calendar.json')
    assert info['inputs']==check_sources() and hashed(ROOT/'Dates.csv')==info['slot_index']
    return info
def price(market,s,stamp,rule,micro):
    d=v.epoch(stamp)
    e=d+v.H
    x=D(micro)/1000000
    if not module['fit'](D(8),market[s][d-v.H].c,rule,x):
        return 'close',('',)*len(SOLD)
    ref=market[s][e].o
    t=module['fit'](D(8),ref,rule,x)
    if t is None:return 'open',('',)*len(SOLD)
    assert v.FLOOR<=t.principal<t.debit<=TICKET
    end=e+24*v.H
    j,kind,raw,px,missing=v.sale(market,s,e,end,t,rule,10,False,False,D(8)-t.debit,v.Decline())
    assert not missing and px is not None and px>0 and kind in ('time','stop') and e<=j<=end
    credit=t.units*px*(1-v.FEE)-x
    return 'ok',(v.iso(e),v.iso(j),kind,t.units,t.price,px,t.debit,credit,credit-t.debit,t.units*(raw-ref))
def integrity(rec,stamp,micro):
    d=v.epoch(stamp)
    a,b,why,qty,buy,sell,debit,credit,net,gross=rec
    assert v.epoch(a)==d+v.H<=v.epoch(b)<=d+25*v.H and why in ('time','stop')
    assert min(qty,buy,sell)>0 and v.FLOOR<=qty*buy<debit<=TICKET
    x=D(micro)/1000000
    assert debit==qty*buy*(1+v.FEE)+x and credit==qty*sell*(1-v.FEE)-x
    assert credit-debit==net<=gross
def run(save):
    info=inputs()
    desired=keys_for(selected())
    old,flow,seen=existing(desired)
    assert flow==info['source_rows'] and len(old)==info['reusable']
    assert len(desired)==len(list(rows(ROOT/'Dates.csv')))==info['unique']
    book,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    small=history.slice_market(tape,*EARLY,v)
    del tape
    out=[]
    uses=Counter()
    statuses=Counter()
    for k,slot in zip(sorted(desired),rows(ROOT/'Dates.csv'),strict=True):
        venue,m,stamp,s=k
        assert (slot['venue'],int(slot['micro']),slot['decision'],slot['symbol'])==k
        assert int(slot['needed'])==desired[k] and int(slot['cached'])==seen[k]
        if k in old:
            rec,source=old[k]
            status='ok'
        else:
            status,rec=price(small if venue=='early'else book,s,stamp,rules[s],m)
            source='new'
        if status=='ok':integrity(rec,stamp,m)
        else:assert status in ('open','close') and not any(rec)
        uses[source]+=1
        statuses[status]+=1
        out.append(dict(venue=venue,micro=m,decision=stamp,symbol=s,status=status,
                        **dict(zip(SOLD,rec,strict=True)),source=source))
    assert uses['new']==info['unpriced'] and statuses.total()==info['unique']
    proof=dict(calendar=CALENDAR,program=hashed(ROOT/'prices.py'),sources=dict(uses),statuses=dict(statuses),
               ledger=keep(ROOT/'Opportunities.csv',table(out),save))
    print(keep(ROOT/'Prices.json',pack(proof),save),proof['ledger'],proof['sources'],proof['statuses'])
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    run(cmd=='save')
