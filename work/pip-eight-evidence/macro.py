"""Outside-signal trial. Offline, annual periods, no routing or instruction path."""
import native as n,macro_prices as mp,earlier
from native import S,H,D,CH,T,ok,iso
from math import floor
from decimal import Decimal
from collections import Counter
import sys
NAMES=['Catch-up','Leadership','Market only']
FR={**n.CASES,'low':n.Friction(fee=21000)}
def decisions(sol,btc,t):
    if any(k not in btc for k in range(t-7*D-H,t,H)):return None
    if any(k not in sol for k in range(t-7*D-S,t,S)):return None
    if sol[t-S][4]<500:return []
    if not (sol[t-S][3]>sol[t-CH-S][3] and btc[t-H]>btc[t-7*D-H]):return []
    b=Decimal(str(btc[t-H]))/Decimal(str(btc[t-D-H]))
    if b<Decimal('1.01'):return []
    strength=Decimal(str(sol[t-S][3]))/Decimal(str(sol[t-D-S][3]))/b
    return [2]+([0]if strength<=Decimal('.98')else[1]if strength>=Decimal('1.02')else[])
def signals(sol,btc,lo,hi):
    ticks=[[]for _ in NAMES];skipped=0;clocks=0
    for t in range(lo,hi-T-S+1,CH):
        result=decisions(sol,btc,t);clocks+=1
        if result is None:skipped+=1
        else:
            for j in result:ticks[j].append(t)
    return ticks,skipped,clocks
def replay(sol,ticks,lo,hi,fr):
    ok(lo in sol and hi-S in sol,'calendar')
    start=sol[lo][0];cash=initial=floor((8-.01*start)*n.U+1e-7)
    gas=10_000_000;last=lo-1;deposited=False;open_gap=None
    records=[];skip=Counter()
    for t in ticks:
        if t<=last:skip['overlap']+=1;continue
        a=t+S
        if a not in sol:skip['no open']+=1;continue
        ok(lo<=t and a+T<=hi,'embargo')
        rate=sol[a][0];u,why=n.affordability(cash,gas,rate,fr.fee,deposited,fr.full)
        if u is None:skip[why]+=1;continue
        qty=floor((u/n.U)/rate*(1-fr.bps/10000)*n.L)
        lock=n.TEMP if fr.persist and not deposited else 0
        deposited=bool(deposited or lock)
        ok(cash>=u and gas>=fr.fee+lock+1150000 and qty>0,'initial funding')
        gas-=fr.fee+lock;cash-=u
        try:end,sale,reason=n.exit_at(sol,a)
        except KeyError as e:
            open_gap=dict(at=e.args[0],signal=t,entry=a,unpriced_raw=qty,paid=u,gas=gas,cash=cash)
            break
        ret=floor(qty/n.L*sale*(1-fr.bps/10000)*(1-fr.extra/10000)*n.U)
        gas-=fr.fee;cash+=ret;last=end
        fees=(rate+sale)*fr.fee/n.L
        locked=lock/n.L*rate
        net=(ret-u)/n.U-fees-locked
        records.append(dict(signal=t,buy=a,sell=end,entry=rate,exit=sale,cash_in=u,raw=qty,cash_out=ret,
           fee=fees,deposit=locked,net=net,reason=reason,gas_left=gas,cash_left=cash))
    vals=[x['net']for x in records];closed=sum(vals)
    stamp=sol[hi-S][3];vs=(cash-initial)/n.U+(gas-10_000_000)*stamp/n.L
    return dict(n=len(records),wins=sum(x>0 for x in vals),net=closed if not open_gap else None,
         no_best=closed-max(vals,default=0)if not open_gap else None,
         vs_idle=vs if not open_gap else None,closed=closed,fees=sum(x['fee']for x in records),
         missing=open_gap,skip=dict(skip),trades=records)
def report(sol,btc,lo,hi):
    ticks,skips,clocks=signals(sol,btc,lo,hi);cases=[]
    for v in ticks:
        d={k:replay(sol,v,lo,hi,fr)for k,fr in FR.items()}
        d['candidates']=len(v)
        d['interval']=None if d['primary']['missing']else n.ci(d['primary']['trades'],lo,hi)
        cases.append(d)
    return dict(lo=lo,hi=hi,coverage=dict(total=clocks,excluded=skips),cases=cases)
def series(x):
    if x in ('a','b','ab','dev'):
        lo,hi=n.bounds(x);return n.tape(x),lo,hi
    lo=n.stamp(x+'-01-01');hi=n.stamp(str(int(x)+1)+'-01-01')
    hist=n.read('historical-index.json')
    table={}
    for m in n.months(iso(lo-8*D)[:7],iso(hi-1)[:7]):
        q,info=earlier.one(m);ok(hist[m]==info,'bad sol month')
        table.update(q)
    return table,lo,hi
def run():
    mp.guard();btc={}
    for info in n.read('macro-series.json'):
        prices,real=mp.load(info['month']);ok(real==info,'btc source')
        btc.update(prices)
    doc={'names':NAMES,'periods':{}}
    for p in ['2021','2022','2023','2024','dev','a','b','ab']:
        q,lo,hi=series(p)
        r=report(q,btc,lo,hi);del q;doc['periods'][p]=r
        print(p,r['coverage']['excluded'],[(z['primary']['n'],round(z['primary']['net'],5)
            if z['primary']['net']is not None else None) for z in r['cases']],flush=True)
    print(n.write('macro-results.json',doc))
if __name__=='__main__':run()

