"""Fixed conversion and trading size sensitivity on historical clocks, no network."""
import math
from decimal import Decimal as F
import panel, native as n
from native import ok,L,U
RATE=F('61.29')
UNIT=RATE/10**9
TEMP=754475
COST={'main':(50000,10,0),'stress':(50000,10,100),'limited':(50000,85,0),
      'both':(50000,85,100),'lower':(21000,10,0)}
RAW=700000
def fits(usdc,gas):
    if gas-(TEMP+50_000)<1_150_000 or usdc<RAW:return False
    cap=min(F('.82'),(F(usdc)/U+gas*UNIT)/10)
    return max(F('.42')+5050000*UNIT,F(RAW)/U+(TEMP+50000)*UNIT)<=cap
def amounts(entry,exit,bps,stress):
    scale=10_000
    raw=int(F(RAW)/U*(scale-bps)/scale/UNIT)
    price=RATE*F(str(exit))/F(str(entry))
    back=int(F(raw)/10**9*price*U*(scale-bps)*(scale-stress)/scale**2)
    return raw,back
def constant(trades,cost):
    fee,bps,stress=cost
    usd=7387100;gas=10_000_000;skipped=0;ledger=[]
    ok(F(usd)/U+gas*UNIT==8,'funding')
    balance=F(0)
    for t in trades:
        if not fits(usd,gas):
            skipped+=1;continue
        raw,back=amounts(t['entry'],t['exit'],bps,stress)
        gas-=fee*2;usd+=back-RAW
        net=F(back-RAW)/U-2*fee*UNIT
        balance+=net
        ok(balance==F(usd)/U+gas*UNIT-8 and min(usd,gas)>=0,'reconcile')
        ledger.append(dict(signal=t['signal'],raw=raw,back=back,net=float(net),gas=gas,usdc=usd))
    return dict(n=len(ledger),wins=sum(x['net']>0 for x in ledger),skipped=skipped,net=float(balance),
          no_best=float(balance)-max((x['net'] for x in ledger),default=0),trades=ledger)
def results(book):
    return {k:{p:{label:constant(data['trades'],arm) for label,arm in COST.items()}for p,data in entry['periods'].items()}for k,entry in book.items()}
if __name__=='__main__':
    doc=results(panel.collect())
    print(n.write('fixed-cost.json',doc))
    for k,r in doc.items():
        a=r['ab']
        if a['main']['net']>0:
            print(k,'ab',a['main']['n'],[round(a[v]['net'],5)for v in COST], 'without best',round(a['main']['no_best'],5),'resets',*[round(r[v]['main']['net'],4)for v in ('dev','a','b','dec')])

