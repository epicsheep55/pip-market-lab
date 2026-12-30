"""One predeclared opportunity per independent account. Existing local price archives only."""
from pathlib import Path
import sys,hashlib,io,csv,json
from decimal import Decimal as D
BASE=Path(__file__).resolve().parent
ROOT=BASE.parent/'patient'
sys.path.insert(0,str(ROOT))
import market as source
from model import *

def eligible(p0,p):return RESERVE*(p0-p)>=820000*MICRO
def recovery(cash,qty,gas,p,z):
    return cash+sale(qty,p,z)*MICRO+(gas-z.fee)*p>=INITIAL
def value(p,qty,stake,z,final):
    return (sale(qty,p,z)-stake)*MICRO-2*z.fee*final

def run(sol,period,panel):
    label,start,end=period
    z=PANELS[panel]
    p0=sol[epoch(start)-1].c
    pT=sol[epoch(end)-1].c
    cash=INITIAL-RESERVE*p0
    assert cash>=0
    untouched=cash+RESERVE*pT
    opening=sol.get(epoch(start)+1)
    full=None
    if opening:
        prior,_=planned(cash,RESERVE,opening.o,z)
        if prior:
            units=quantity(prior,opening.o,z)
            full=value(pT,units,prior,z,pT)
    r=dict(account=label,panel=panel,status='unused',initial_price=spot(p0),trigger_at_or_below=spot(p0-82*PRICE),
        signal_time=None,signal_close=None,attempt_time=None,entry=None,entry_price=None,stake_micro=None,
        qty_lamports=None,recovery_signal=None,recovery_close=None,exit_hour=None,exit_type=None,
        exit_price=None,exposure=0,freeze_at=None,sale_micro=None,fee_lamports=0,
        contribution=None,pnl_timed=None,untouched=usd(untouched),terminal=None,
        full_hold_contribution=usd(full),vs_full_hold=None,same_entry_hold=None,vs_same_entry=None)
    def idle():
        r.update(contribution='0',pnl_timed='0',terminal=usd(untouched),vs_full_hold=usd(-full) if full is not None else None)
        return r
    def unknown(why,t):
        r.update(status=why,freeze_at=stamp(t))
        return r
    for m in range(start,end):
        t=epoch(m)
        prev=sol.get(t-1)
        if not prev:return unknown('unknown_signal',t-1)
        if not eligible(p0,prev.c):continue
        e=t+1
        r.update(signal_time=stamp(t),signal_close=spot(prev.c),attempt_time=stamp(e))
        if not sol.get(e):
            r.update(status='missing_entry')
            return idle()
        ep=sol[e].o
        stake,kind=planned(cash,RESERVE,ep,z)
        if not stake:
            r.update(status=kind)
            return idle()
        qty=quantity(stake,ep,z)
        cash-=stake*MICRO
        gas=RESERVE-z.fee
        assert gas>=MINIMUM+z.fee and cash>=0 and qty>0
        passive=value(pT,qty,stake,z,pT)
        r.update(entry=stamp(e),entry_price=spot(ep),stake_micro=stake,qty_lamports=qty,
                 fee_lamports=z.fee,same_entry_hold=usd(passive))
        break
    else:return idle()
    target_time=None
    next_months={epoch(h) for h in range(m+1,end)}
    for j in range(e,epoch(end)):
        if j in next_months and recovery(cash,qty,gas,sol[j-1].c,z):
            target_time=j+1
            r.update(recovery_signal=stamp(j),recovery_close=spot(sol[j-1].c))
        k=sol.get(j)
        if j==target_time:
            if not k:return unknown('unknown_exit',j)
            x=k.o
            event='recovery'
            break
        if not k:return unknown('unknown_stop',j)
        r['exposure']+=1
        if breach(qty,stake,ep,k.l,z):
            event='stop'
            x=k.l
            break
    else:
        x=pT
        j=epoch(end)-1
        event='forced'
    received=sale(qty,x,z)
    cash+=received*MICRO
    gas-=z.fee
    final=cash+gas*pT
    net=value(x,qty,stake,z,pT)
    timed=(received-stake)*MICRO-z.fee*(ep+x)
    assert net==final-untouched and r['exposure']==j-e+int(event!='recovery')
    r.update(status='sold',exit_hour=stamp(j),exit_type=event,exit_price=spot(x),sale_micro=received,
         fee_lamports=2*z.fee,contribution=usd(net),pnl_timed=usd(timed),terminal=usd(final),
         vs_full_hold=usd(net-full) if full is not None else None,vs_same_entry=usd(net-passive))
    return r

def serialize(name,obj):
    path=BASE/name
    assert path.resolve()==path and path.parent==BASE
    if name.endswith('.csv'):
        stream=io.StringIO()
        w=csv.DictWriter(stream,fieldnames=list(obj[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(obj)
        raw=stream.getvalue().encode('utf8')
    else:raw=(json.dumps(obj,allow_nan=False,sort_keys=True,indent=2)+'\n').encode('utf8')
    if path.exists():assert path.read_bytes()==raw
    else:
        with path.open('xb') as f:f.write(raw)
    return hashlib.sha256(raw).hexdigest()
def main():
    previous=json.loads((ROOT/'inputs.json').read_bytes())
    digests={f['name']:f['sha256'] for f in previous['SOL']['files']}
    tape={}
    names={}
    for m in range(START-1,END):
        v,b,f=source.archive('SOL',m)
        assert f['sha256']==digests[f['name']]
        names[f['name']]=f['sha256']
        tape.update(v)
    with (ROOT/'accounts.csv').open(encoding='utf8') as fp:
        controls={(r['account'],r['panel']):r['contribution'] for r in csv.DictReader(fp) if r['rule']=='hold'}
    allrows=[]
    for p in PERIODS:
        for z in PANELS:
            r=run(tape,p,z)
            assert D(controls[p[0],z])==D(r['full_hold_contribution'])
            allrows.append(r)
            if p[0]=='continuous' or z=='primary':print(r)
    assert len(allrows)==30
    receipt=serialize('accounts.csv',allrows)
    serialize('receipt.json',dict(results=receipt,sol_digests=names,
      code={f:hashlib.sha256((BASE/f).read_bytes()).hexdigest() for f in ('Protocol.md','run.py','fixtures.py')},
      market_dependencies={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in ('model.py','market.py')},
      statuses=Counter(t['status'] for t in allrows),exits=Counter(t['exit_type'] for t in allrows if t['exit_type'])))
if __name__=='__main__':main()
