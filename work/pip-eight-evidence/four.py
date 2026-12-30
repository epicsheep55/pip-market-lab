"""Precommitted comparison on four archived Solana pools. All prices are indicative."""
from __future__ import annotations
import json,math,time,sys,random
from collections import Counter
from statistics import mean,median
from decimal import Decimal as F
from pathlib import Path
import native as n
from native import S,H,D,ok,stamp,iso,ROOT,dump,read
from pools import DATES,NAMES,OLD,PUBLIC,source,snapshot
import machine
START=stamp('2026-12-25T15:00')
MIDDLE=stamp('2026-12-26T01:00')
CLOSE=stamp('2026-12-26T12:00')
DEV=stamp('2026-12-23T15:00')
DEV_END=stamp('2026-12-25T13:00')
MARK=F('0.9871920631902439')
RATIO=F('0.9730256097560975')
RATE=F('61.29')/10**9
TOK=767350
WRAP=754475
LABELS=('Rising leader','Rebounding laggard','High volume leader','Breadth control')
MODES=('ceiling','lower','existing')
U=10**6
def validate(pkt,r,end):
    ok((pkt['mint'],pkt['quote'],pkt['pair'],pkt['venue'],pkt['interval'])==
       (r['mint'],r['quote_mint'],r['pair'],r['dex_id'],5)and
       end<=pkt['fetched_at']<=time.time()+3,'wrong window or source')
    out={}
    last=0
    for t,a,h,l,c,v in pkt['bars']:
        ok(t%300==0 and last<t and t+S<=end and 0<l<=min(a,c)<=max(a,c)<=h
           and all(math.isfinite(x)and x>0 for x in [a,h,l,c,v]),'bad bar')
        out[t]=(a,h,l,c,v);last=t
    return out
def tapes(stage,unsealed=False):
    ok(stage in ('dev','first','last'),'stage')
    if unsealed:ok(stage=='dev','development only')
    refs=snapshot() if unsealed else source()
    data={};checks={}
    for name,r in refs.items():
        orig=OLD/'fixed'/'fixed'/(r['pair']+'-5.json')
        data[name]=validate(json.loads(orig.read_bytes()),r,stamp('2026-12-25T14:05'))
        if stage=='dev':continue
        receipts=[json.loads(x)for x in (PUBLIC/'results.jsonl').read_bytes().splitlines()]
        for tag in (['first']if stage=='first'else['first','last']):
            src=PUBLIC/tag/(name+'.json')
            encoded=src.read_bytes()
            matches=[u for u in receipts if u['stage']==tag and u['symbol']==name and u['status']=='ok']
            ok(len(matches)==1 and matches[0]['hash']==n.sha(encoded)and matches[0]['cut']==DATES[tag],'receipt')
            pkt=json.loads(encoded);updated=validate(pkt,r,DATES[tag])
            ok(len(updated)==matches[0]['bars'] and matches[0]['time']>=pkt['fetched_at'],'response')
            # Original and first interval are locked. Never backfill a gap with a newer snapshot.
            cut=stamp('2026-12-25T14:05')if tag=='first'else DATES['first']
            overlap=set(data[name])&set(updated)
            checks[(tag+' '+name)]=dict(n=len(overlap),changed=sum(data[name][t]!=updated[t]for t in overlap))
            data[name].update({t:v for t,v in updated.items()if t>=cut})
    return data,refs,checks
def select(data,refs,t,rng):
    ranked=sorted(refs,key=lambda k:refs[k]['mint'])
    perf={};late={};burst={}
    for k in ranked:
        a=[data[k].get(t-H+j*S)for j in range(12)]
        if any(v is None for v in a):return None
        perf[k]=a[-1][3]/a[0][0]-1
        late[k]=a[-1][3]/a[-1][0]-1
        burst[k]=a[-1][4]>=2*median(v[4]for v in a[:-1])
    lead=max(ranked,key=perf.get)
    slow=min(ranked,key=perf.get)
    breadth=sum(x>0 for x in perf.values())>=3
    return [lead if breadth else None,slow if perf[slow]<=-.05 and late[slow]>0 else None,
            lead if perf[lead]>0 and burst[lead]else None,rng.choice(ranked)if breadth else None]
def starting(mode):
    exist=mode=='existing'
    return dict(cash=7387100,gas=10000000,bridge=exist,held=set(NAMES)if exist else set())
def terms(state,k,mode):
    equity=F(state['cash'])/U+state['gas']*RATE
    maximum=min(F('.82'),equity/10)
    if maximum<F('.42')+5050000*RATE:return None,'full reserve'
    plan=min(int(maximum*100)*10000,state['cash'])
    u=min(plan,int((maximum-(TOK+WRAP+50000)*RATE)*U))
    if u<420000:return None,'too small'
    rent=int(k not in state['held'])*TOK+int(not state['bridge'])*WRAP
    fee=21000 if mode=='lower'else 50000
    if state['gas']-rent-fee<1150000:return None,'native fee balance'
    if u>state['cash']:return None,'cash'
    basis=F(u)/U+(rent+fee)*RATE
    immediate=F(int(u*RATIO))/U
    mark=F(u)*MARK/U
    ok(basis<=maximum,'spending limit')
    if immediate-(fee+50000)*RATE<F(u)/U*F('.95'):return None,'immediate return'
    if min(mark,F(u)/U*F('.97'),immediate)-50000*RATE<=basis*F('.85'):return None,'stop at entry'
    trigger=(basis*F('.85')+50000*RATE)/immediate
    return dict(u=u,deposit=rent,fee=fee,trigger=float(trigger)),None
def outcome(q,t,order):
    begin=t+S
    if begin not in q:return None
    price=q[begin][0]
    mode='time'
    for j in range(12):
        a=q.get(begin+S*j)
        if a is None:return None
        if a[2]<=price*order['trigger']:
            exit=a[2];mode='stop';break
        exit=a[3]
    qty=int(F(order['u'])*MARK/F(str(price)))
    back=int(F(qty)*F(str(exit))*RATIO/MARK)
    cost=order['deposit']+order['fee']+50000
    net=F(back-order['u'])/U-cost*RATE
    ok(qty>0 and back>=0,'nonpositive quantity')
    return dict(**order,raw=qty,back=back,net=float(net),stress=float(net-F(back)/U*F('.01')),
        first=begin,last=begin+(j+1)*S,move=exit/price-1,reason=mode)
def walk(rows,data,i,mode):
    a=starting(mode);last=0;events=[];count=Counter();unresolved=None
    for t,z in rows:
        if z is None:
            count['missing setup']+=1;continue
        k=z[i]
        if k is None:count['no signal']+=1;continue
        if t<last:count['occupied']+=1;continue
        b,error=terms(a,k,mode)
        if error:count[error]+=1;continue
        r=outcome(data[k],t,b)
        if r is None:
            unresolved=dict(t=t,k=k);break
        a['cash']+=r['back']-r['u'];a['gas']-=r['deposit']+r['fee']+50000
        a['held'].add(k);a['bridge']=True
        events.append(dict(t=t,k=k,**r))
        last=r['last']
    gain=sum(x['net']for x in events)
    ok(abs(gain-float(F(a['cash'])/U+a['gas']*RATE-8))<1e-9,'unreconciled')
    return dict(closed=len(events),positive=sum(x['net']>0 for x in events),
        net=None if unresolved else gain,stress=None if unresolved else sum(x['stress']for x in events),
        no_best=None if unresolved else gain-max((x['net']for x in events),default=0),
        fees=sum(float((x['fee']+50000)*RATE)for x in events),rent=sum(float(x['deposit']*RATE)for x in events),
        pending=unresolved,blocked=dict(count),trades=events)
def history(q,t):
    hours=[]
    for j in range(61,1,-1):
        first=t-j*H+S
        if any(h not in q for h in range(first-S,first+H,S)):continue
        ok(first+H<=t-H+S,'forward bar')
        hours.append([tuple(v/q[a-S][3]for v in q[a][:4])for a in range(first,first+H,S)])
    return hours
def predict(tm,q,t):
    h=history(q,t)
    if len(h)<20:return dict(reason='less than 20 hours')
    entry=t+S
    if any(k not in q for k in range(entry,entry+H,S)):return dict(reason='outcome gap')
    # Normalize to 100 for down-to-cents percentiles on very small prices.
    pool=[[]]+[list(b)for b in zip(*h)]
    mc=tm.simulate(pool,100,85,120,0,12,replays=10000,seed=19,window=0)
    base=q[entry][0];target=q[entry+H-S][3]/base
    down=min(q[z][2]for z in range(entry,entry+H,S))/base<=.85
    out=dict(n=len(h),actual=target,stop=down)
    def compare(low,high,prob):
        # 90% interval score and Brier score for an intrahour touch of -15%.
        penalty=20*max(0,low-target,target-high)
        return dict(low=low,high=high,cover=low<=target<=high,score=high-low+penalty,p_stop=prob,brier=(prob-down)**2)
    # The skill counts target first. Compute unconditional stop touch on identical draws for the Brier check.
    mc['until']=iso(entry+H)[-5:]
    out['skill']=dict(verdict=tm.verdict(mc),notes=tm.verdict_notes(mc),p5=mc['p5_close'],p95=mc['p95_close'],target=mc['p_target'],stop=mc['p_stop'],neither=mc['p_neither'],green=mc['p_green'],
        median=mc['median_close'],avg=mc['avg_R'])
    for step,key in ((1,'independent'),(3,'blocks'),(12,'intact')):
        rng=random.Random(19)
        sims=[];hits=0
        for j in range(10000 if step!=12 else len(h)):
            close=1.;low=1.
            for z in range(0,12,step):
                block=h[j]if step==12 else rng.choice(h)
                for col in block[z:z+step]:
                    low=min(low,close*col[2]);close*=col[3]
            sims.append(close);hits+=low<=.85
        sims.sort()
        lower=tm.pct(sims,.05);upper=tm.pct(sims,.95)
        if step==1:ok(abs(mc['p5_close']/100-lower)<.000051 and abs(mc['p95_close']/100-upper)<.000051,'replay prices')
        out[key]=compare(lower,upper,hits/len(sims))
    return out
def run(stage):
    limits={'dev':(DEV,DEV_END),'first':(START,MIDDLE),'last':(START,CLOSE)}
    lo,hi=limits[stage]
    data,refs,checks=tapes(stage)
    tm=machine.engine();rng=random.Random(19)
    rows=[(t,select(data,refs,t,rng))for t in range(lo,hi,H)]
    forecasts=[]
    for t,ideas in rows:
        if ideas is None:continue
        for k in sorted(set(ideas)-{None}):
            forecasts.append(dict(t=t,k=k,**predict(tm,data[k],t)))
    groups={'all':rows}
    if stage=='last':groups.update(first=[r for r in rows if r[0]<MIDDLE],second=[r for r in rows if r[0]>=MIDDLE])
    stats={}
    for key,part in groups.items():
        stats[key]={m:[walk(part,data,i,m) for i in range(len(LABELS))] for m in MODES}
    if stage=='last':
        first=read('pool-first.json')
        ok(first['stats']['all']==stats['first'] and first['rows']==json.loads(dump(groups['first'])),'first sample changed')
    results=dict(stage=stage,rows=rows,stats=stats,names=LABELS,forecasts=forecasts,checks=checks,seed=19)
    print(n.write('pool-'+stage+'.json',results),'gaps',sum(x is None for t,x in rows),'forecasts',len(forecasts))
    for k,v in stats['all'].items():print(k,[(m['closed'],m['positive'],round(m['net'],5)if m['net']!=None else None,m['blocked'])for m in v])
if __name__=='__main__':run(sys.argv[1])