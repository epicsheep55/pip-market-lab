"""Causal 5m SOL/USDC spot comparators. Local public price files only."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
from pathlib import Path
from statistics import median,mean
from collections import Counter
from math import floor
import sys,random,time,json,hashlib
from spot import ROOT,sha,ok,months,spool
S=300;H=3600;D=24*H;CH=6*H;T=72*H;L=10**9;U=10**6
RULES=('Trend pullback','Panic bounce','Fast reversal','Seven-day breakout',
       'Trend reclaim','Deep drawdown','Volume breakout','Broad momentum')
SEED=19
PERIODS={'dev':('2025-01-01','2026-01-01'),'a':('2026-01-01','2026-06-01'),
    'b':('2026-06-01','2026-12-01'),'ab':('2026-01-01','2026-12-01'),
    'dec':('2026-12-01','2026-12-25')}
def dump(x):
    return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def write(name,data):
    dst=ROOT/name
    ok(dst.resolve()==dst and dst.is_relative_to(ROOT),'invalid destination')
    raw=dump(data)
    if dst.is_file():ok(dst.read_bytes()==raw,'result mismatch '+name)
    else:
        with dst.open('xb')as f:f.write(raw)
    return sha(raw)
def read(f):
    return json.loads((ROOT/f).read_bytes())
def stamp(s):return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())
def bounds(p):return tuple(map(stamp,PERIODS[p]))
def iso(s):return datetime.fromtimestamp(s,timezone.utc).strftime('%Y-%m-%d %H:%M')
def hashes(files):
    return {n:sha((ROOT/n).read_bytes())for n in files}
def check_seal():
    ok(sha((ROOT/'sealed.json').read_bytes())=='35fd36c86bb03fc4d96e4d1a2296dea0a7da3ec4a4db8546d94370b260f9b5fb','wrong plan')
    rec=read('sealed.json')
    ts=rec.pop('ts')
    ok(ts<stamp('2026-12-25T15:00') and rec==hashes(rec),'initial freeze mismatch')
def confirm():
    check_seal()
    dev=read('selection.json')
    ok(dev['files']==hashes(dev['files']),'development inputs changed')
    ok(dev['study']==sha((ROOT/'native-dev.json').read_bytes()),'selection input')
    ok(dev['rule']==winner(read('native-dev.json')['trials'])[0],'selection error')
    return dev['rule']
def tape(period):
    check_seal()
    lo,hi=bounds(period)
    if period!='dev':confirm()
    first=iso(lo-62*D)[:7]
    last=iso(hi-1)[:7]
    data={}
    for m in months(first,min(last,'2026-11')):
        data.update(spool('SOLUSDC',m))
    if period=='dec':
        from tail import load_tail
        data.update(load_tail())
    return data
@dataclass(frozen=True)
class Friction:
    bps:int=10
    extra:int=0
    persist:bool=False
    full:bool=False
    fee:int=50000
CASES={'primary':Friction(),'stress':Friction(extra=100),'limits':Friction(bps=85),
        'both':Friction(bps=85,extra=100),'locked':Friction(persist=True),'reserve':Friction(full=True)}
TEMP=754475
def close6(q,t):return q[t-S][3]
def flags(q,t):
    # Decision at t, last known open t-S. The t candle has not happened.
    if q[t-S][4]<500:return ()
    p=[close6(q,t-i*CH)for i in range(121)]
    week=mean(p[:28]);long=mean(p[:120]);r1=p[0]/q[t-H-S][3]-1
    six=p[0]/p[1]-1;day=p[0]/p[4]-1;seven=p[0]/p[28]-1
    vol=[sum(q[k][4]for k in range(t-(i+1)*CH,t-i*CH,S))for i in range(29)]
    checks=(week>long and day<0 and six>=.01,
            day<=-.07 and six>0,
            six<=-.05 and r1>0,
            p[0]>max(p[1:29])and week>long,
            p[0]>week and p[1]<=mean(p[1:29])and week>long,
            p[0]<=.8*max(p[1:29])and six>0,
            vol[0]>=2*median(vol[1:]) and p[0]>max(p[1:9]),
            seven>.1 and day>.02 and 0<=six<=.03)
    return [i for i,x in enumerate(checks)if x]
def candidates(q,lo,hi):
    ok(lo%CH==hi%CH==0 and hi>lo+T+S,'interval')
    gap=[t for t in range(lo-30*D-S,hi,S) if t not in q]
    ok(not gap,'incomplete tape, first gap '+iso(gap[0]if gap else lo)+' total '+str(len(gap)))
    table=[[]for _ in RULES]
    for t in range(lo,hi-T-S+1,CH):
        for i in flags(q,t):table[i].append(t)
    return table
def exit_at(q,entry,finish=None):
    price=q[entry][0];stop=price*.88;target=price*1.18
    if finish is not None:
        return finish,q[finish-S][3],'hold'
    for k in range(entry,entry+T,S):
        _,h,l,c,_=q[k]
        if l<=stop:return k+S,l,'stop'
        if h>=target:return k+S,min(target,c),'target'
    return entry+T,q[entry+T-S][3],'time'
def affordability(available,gas,price,fee,has=False,full=False):
    equity=available/U+gas/L*price
    cap=min(.82,equity*.1)
    # Reserve transient funding even in the sensitivity with a prior deposit.
    temp=0 if has else TEMP
    principal=floor(min(available/U,cap-(fee+temp)/L*price)*100+1e-11)*10_000
    if full and .42+.00505*price>cap:return None,'full reserve'
    if principal<420000:return None,'ticket'
    if gas-temp-fee<1000000+3*50000:return None,'gas'
    ok(principal/U+(temp+fee)/L*price<=cap+1e-12 and principal<=available,'size')
    return principal,None
def path(q,ticks,lo,hi,fr,benchmark=False):
    first=q[lo][0]
    cash=floor((8-.01*first)*U+1e-7)
    ok(cash>=0 and cash/U+.01*first<=8+1e-9,'opening cash')
    initial=cash;gas=10_000_000;start=gas
    trades=[];blocked=Counter();latest=lo-1;loan=False
    fee=fr.fee
    for t in ticks:
        if t<=latest:
            blocked['overlap']+=1;continue
        entry=t+S
        ok(entry>=lo and (benchmark or entry+T<=hi),'out of range')
        price=q[entry][0]
        u,reason=affordability(cash,gas,price,fee,loan,fr.full)
        if not u:blocked[reason]+=1;continue
        locked=TEMP if fr.persist and not loan else 0
        if locked:loan=True
        end,sale,why=exit_at(q,entry,hi if benchmark else None)
        qty=floor((u/U)/price*(1-fr.bps/10000)*L)
        returned=floor(qty/L*sale*(1-fr.bps/10000)*(1-fr.extra/10000)*U)
        ok(0<qty and 0<=returned and end<=hi and entry<end,'sale')
        gas-=2*fee+locked
        ok(gas>=1_000_000,'gas exhausted')
        cash+=returned-u
        gross=(returned-u)/U
        network=(price+sale)*fee/L
        rent=locked/L*price
        net=gross-network-rent
        trades.append(dict(signal=t,buy=entry,sell=end,entry=price,exit=sale,
             cash_in=u,raw=qty,cash_out=returned,fee=network,deposit=rent,net=net,reason=why,
             gas_left=gas,cash_left=cash))
        latest=end
    amounts=[x['net']for x in trades]
    total=sum(amounts);fees=sum(x['fee']for x in trades);locks=sum(x['deposit']for x in trades)
    ok(abs((cash-initial)/U-fees-locks-total)<1e-9,'settlement')
    final=q[hi-S][3]
    mark=(cash-initial)/U+(gas-start)/L*final
    dd=peak=level=0.
    for n in amounts:
        level+=n;peak=max(peak,level);dd=max(dd,peak-level)
    return dict(n=len(trades),win=sum(v>0 for v in amounts),net=total,no_best=total-max(amounts,default=0),
       vs_idle=mark,pre_network=(cash-initial)/U,fees=fees,locked=locks,ending_dollars=cash/U+gas/L*final,
       passive_dollars=initial/U+start/L*final,gas=gas,closed_dd=dd,
       exits=dict(Counter(x['reason']for x in trades)),skipped=dict(blocked),trades=trades)
def ci(trades,lo,hi,seed=SEED,nsim=10000):
    n=(hi-lo)//D
    days=[0.]*n
    for x in trades:days[(x['sell']-lo-1)//D]+=x['net']
    rng=random.Random(seed)
    full,tail=divmod(n,7)
    roll=[sum((days+days)[i:i+7])for i in range(n)]
    extra=[sum((days+days)[i:i+tail])for i in range(n)]
    z=sorted(sum(rng.choice(roll)for j in range(full))+rng.choice(extra)for k in range(nsim))
    return [z[int(nsim*.025)],z[int(nsim*.975)-1]]
def score(v):
    return min(v['primary']['no_best'],v['stress']['net'],v['limits']['net'])
def winner(trials):
    rank=sorted(((i,score(t))for i,t in enumerate(trials)if t['primary']['n']>=20),key=lambda x:(-x[1],x[0]))
    ok(len(rank)>0,'no rankable strategies')
    return rank[0]
def run(p):
    q=tape(p);lo,hi=bounds(p)
    cal=candidates(q,lo,hi)
    table=[]
    for i,ticks in enumerate(cal):
        row={k:path(q,ticks,lo,hi,v)for k,v in CASES.items()}
        row['interval']=ci(row['primary']['trades'],lo,hi)
        row['counts']=len(ticks)
        table.append(row)
    comp=path(q,[lo],lo,hi,CASES['primary'],benchmark=True)
    report=dict(begin=lo,end=hi,series=len(q),hash=sha(dump(sorted(q.items()))),hold=comp,
        names=RULES,trials=table,seed=19)
    digest=write('native-'+p+'.json',report)
    print('period',p,len(q),digest[:12],'hold',round(comp['net'],5))
    for i,r in enumerate(table):
        a=r['primary']
        print(i,RULES[i],a['n'],a['win'],*[round(r[k]['net'],4)for k in CASES],*[round(u,4)for u in r['interval']])
    if p=='dev':
        i,metric=winner(table)
        bind=dict(study=digest,rule=i,score=metric,files=hashes(['sealed.json','Native.md','native.py','sample1.json']))
        print('selected',RULES[i],metric,write('selection.json',bind))
    else:
        i=confirm()
        print('fixed leader',RULES[i],score(table[i]))
if __name__=='__main__':run(sys.argv[1])
