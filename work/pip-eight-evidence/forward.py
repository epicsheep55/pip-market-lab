"""A manually invoked, read-only research check on the already scheduled public observations."""
import json, math, sys, time
from statistics import mean
import event, native as n, machine, tail, rotation_tm
from native import ok,ROOT,S,H,D,U,L
NH=6*H
def source_hash():
    return n.hashes(['event-freeze.json','Forward.md','forward.py','native.py','machine.py','tail.py','rotation_tm.py'])
def guard():
    event.guard()
    v=n.read('forward-lock.json')
    ok(v['sealed']<event.WINDOWS[0] and source_hash()==v['inputs'],'plan mismatch')
def tape(limit):
    q={};pack={}
    for m in ('2026-10','2026-11'):q.update(n.spool('SOLUSDC',m))
    q.update(tail.load_tail())
    for j in range(limit+1):
        file='event-'+str(j)+'.json'
        if not(ROOT/file).exists():continue
        v=n.read(file);at=event.WINDOWS[j]
        ok(v['at']==at and at+S<=v['observed']<at+900,'invalid window')
        pack[j]=v
        for t,row in v.get('bars',[]):
            ok(t>=event.BASE and t+S<=at+S and t%S==0,'invalid candle')
            if t not in q:q[t]=row
    return q,pack
def inputs(q,t):
    side=[];move=[]
    for j in range(60,0,-1):
        a=t+S-j*D
        ok(a+NH<=t-18*H+S,'prior')
        if not all(k in q for k in range(a-S,a+NH,S)):continue
        side.append([tuple(f/q[k-S][3]for f in q[k][:4])for k in range(a,a+NH,S)])
        move.append(q[a+NH-S][3]/q[a][0]-1)
    return side,move
def hurdle(return_min,price):
    ok(type(return_min)is int and 0<return_min<10**8 and math.isfinite(price) and price>0,'minimum')
    amount=.70+price*.0001
    return amount/(return_min/U)-1,amount/(return_min/U*.99)-1
def qualify(a,b,higher):
    return bool(math.isfinite(a)and math.isfinite(b)and min(a,b)>higher)
def forecast(j):
    guard()
    ok(0<=j<3,'forecast index')
    q,points=tape(j)
    t=event.WINDOWS[j]
    ok(time.time()>=t+S and time.time()<t+NH,'too late for ex ante decision')
    forecast='prospect-'+str(j)+'.json'
    ok(not (ROOT/forecast).exists(),'forecast made')
    first=points.get(j)
    hs,moves=inputs(q,t)
    out=dict(i=j,t=t,evidence=n.sha(n.dump(first)),history_days=len(hs),pick=False,raw=None,skill=None,high=None)
    if len(hs)<20:out.update(state='Insufficient history')
    else:
        tm=machine.engine()
        model=tm.simulate([[]]+[list(u)for u in zip(*hs)],100,88,118,0,72,replays=10000,seed=19,window=0)
        model['until']=n.iso(t+NH+S)[-5:]
        x={k:v for k,v in model.items()if k not in ('bands','hist','sample_paths')}
        x.update(verdict=tm.verdict(model),notes=tm.verdict_notes(model))
        hist=[]
        for period in hs:
            a=1.
            for _,high,low,close in period:
                if a*low<=.88:hist.append(('stop',-1.));break
                if a*high>=1.18:hist.append(('target',1.5));break
                a*=close
            else:hist.append(('time',(a-1)/.12))
        prev=dict(n=len(hist),targets=sum(k=='target'for k,v in hist),stops=sum(k=='stop'for k,v in hist),
            neither=sum(k=='time'for k,v in hist),avg=mean(x for k,x in hist))
        out.update(skill=x,prior=prev,median=model['median_close']/100-1,intact=mean(moves),
                   state='No valid opening quote')
        if first and first['reason']=='paired':
            event.check_tick(first['buy'],t,event.RAW)
            event.check_tick(first['reverse'],t,first['buy']['minimum'])
            ok(event.opening(first['buy'],first['reverse'],first['sol'])=='paired','bad opening')
            min_out=first['reverse']['minimum']
            h1,h2=hurdle(min_out,first['sol'])
            y=qualify(out['median'],out['intact'],h2)
            out.update(low=h1,high=h2,raw=min_out,pick=y,state='Paper entry'if y else 'Stay idle')
    out['frozen']=time.time();ok(out['frozen']<t+NH,'late forecast')
    print(n.write(forecast,out),out['state'],out.get('median'),out.get('intact'),out.get('high'))
def short(q,t):
    if any(k not in q for k in range(t+S,t+NH+S,S)):return None
    a=t+S;entry=q[a][0]
    reason='clock';exit_px=q[t+NH][3];stop=t+NH+S
    for k in range(a,a+NH,S):
        if q[k][2]<=.88*entry:reason='stop';exit_px=q[k][2];stop=k+S;break
        if q[k][1]>=1.18*entry:reason='target';exit_px=min(q[k][3],1.18*entry);stop=k+S;break
    r=q[t+NH][3]/entry-1
    fit=.70+entry*.000804475<=.80
    raw=math.floor(.70/entry*.999*L)
    receipt=math.floor(raw/L*exit_px*.999*U)
    gain=(receipt-700000)/U-.00005*(entry+exit_px)if fit else None
    return dict(start=a,end=stop,first=entry,final=exit_px,raw_change=r,eligible=fit,reason=reason,net=gain)
def report():
    guard()
    q,points=tape(3)
    results=event.summarize()
    rows=[]
    for j,t in enumerate(event.WINDOWS[:3]):
        o=results[j]if results else dict(status='No price observations'if time.time()>=t+900 else'Awaiting reading')
        f='prospect-'+str(j)+'.json'
        d=n.read(f)if (ROOT/f).exists()else None
        if d:
            ok(d['i']==j and d['t']==t and t+S<=d['frozen']<t+NH
                and d['evidence']==n.sha(n.dump(points.get(j))),'sealed forecast')
        # Later observed marks are used only for the separate diagnostic, never the projection.
        labels=list(n.flags(q,t))if all(k in q for k in range(t-30*D-S,t,S))else None
        row=dict(t=t,review=o,projection=d,direction=short(q,t),signals=labels,paper=None)
        if d and d['high']is not None:
            ok(d['pick']==qualify(d['median'],d['intact'],d['high']),'changed pick')
            ok(points[j]['observed']<d['frozen'],'early observation')
            if not d['pick']:row['paper']=0
            elif o.get('status')=='quoted':row['paper']=o['net']
        rows.append(row)
    return rows
def once(j):
    guard()
    t=event.WINDOWS[j]
    ok(t+S<=time.time()<t+900,'request must start in window')
    if event.wait_idle(t+851,10):event.run(j)
    else:print('No scanner opening for the initial price request')
    if j<3:forecast(j)
if __name__=='__main__':
    cmd=sys.argv[1]
    if cmd=='seal':
        event.guard()
        ok(time.time()<event.WINDOWS[0],'late seal')
        print(n.write('forward-lock.json',dict(inputs=source_hash(),sealed=time.time())))
    elif cmd=='once':once(int(sys.argv[2]))
    elif cmd=='forecast':forecast(int(sys.argv[2]))
    elif cmd=='status':
        for v in report():print(n.iso(v['t']),v['review'].get('status'),v['review'].get('net'),
              v['projection']['state']if v['projection']else 'No recorded forecast',v['signals'],v['direction'])

