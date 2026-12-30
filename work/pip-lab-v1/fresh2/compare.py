"""Precommitted timing and portfolio rules in millionths of a dollar."""
from history import *
def pick(arm,inputs,mood,exact=None):
    ok(1<=arm<=15 and len(inputs)==7)
    if arm<13:return rules.pick(arm,inputs,ROSTER,mood)
    btc=inputs[ROSTER.index('BTCUSDT')]
    n=sum(z is not None for z in inputs)
    if n<4 or (arm!=15 and (btc is None or min(btc[3:5])<=0)):return None
    up=sum(bool(v and v[2]>0)for v in inputs)
    if arm!=14 and 5*up<3*n:return None
    if arm==13:return rules.pick(10,inputs,ROSTER,mood)
    ranked=[]
    for j,v in enumerate(inputs):
        if v is None:continue
        a,b,c,d,e,_,vol,side=v[:8]
        if arm==14 and min(a,d,e)>0 and b<0:ranked.append((b,j))
        if arm==15 and c>0 and (exact[j]if exact is not None else side>.55 and vol>=1.5 and 0<b<=.08):
            ranked.append((-side,j))
    return min(ranked)[1] if ranked else None
def current(pin,h):
    locked(pin)
    q=get(ROOT/'Prepared.json')
    ok(sha(q)==h)
    doc=json.loads(q)
    ok(doc['pin']==pin and sha(get(ROOT/'Archives.json'))==doc['archive'])
    features=get(ROOT/'available.jsonl')
    ok(sha(features)==doc['features'])
    return doc,features
def choose(features,arm):
    selected=[]
    for k,row in enumerate(features.splitlines()):
        i,score,obs,flags=json.loads(row)
        ok(len(flags)==len(obs)==7 and all(type(f)is bool for f in flags))
        ok(i==SCHEDULE[k])
        selected.append((i,pick(arm,obs,score,flags)))
    ok(len(selected)==len(SCHEDULE))
    return selected
def buying(x,start,end,wait,bp,fee,strict=True):
    j=x.syms.index('BTCUSDT')
    if strict and any(x.col(j,i,0)<=0 for i in range(start+wait,end)):return None
    a=x.col(j,start+wait,0)
    b=x.col(j,end-1,0)
    return m.cost(m.LIMIT,b/a,bp,fee)if min(a,b)>0 else None
def observed(x,j,entry,length):
    stop_at=entry+length
    a=x.col(j,entry,0)
    if a<=0:return 'no_entry',entry,0
    barrier=D(str(a))*85
    for k in range(entry,stop_at):
        price=x.col(j,k,0)
        if price<=0:return 'unpriced',k,0
        if D(str(x.col(j,k,2)))*100<=barrier:
            return 'stop',k,min(.85,price/a)
    p=x.col(j,stop_at,0)
    if p<=0:return 'unpriced',stop_at,0
    return 'time',stop_at,p/a
def path(x,signals,arm,start,end,delay,case,span):
    label,bp,flat=case
    st=x.start
    a=(ts(start)-st)//H
    b=(ts(end)-st)//H
    ok(1<=arm<=15 and delay in (1,2) and 168<=a<b<=x.n)
    length=HOLDS[arm-1]
    busy=a-1
    peak=cash=m.START
    draw=0
    trace=[]
    audit=collections.Counter()
    gap=None
    mark=lambda k:st+k*H
    for i,j in signals:
        if i<a:continue
        if i>=b:break
        audit['checks']+=1
        if j is None:continue
        audit['signals']+=1
        if busy>=i:audit['held']+=1;continue
        entry=i+delay
        if entry+length>=b:audit['late']+=1;continue
        amount=m.position(cash,flat)
        if not amount:audit['minimum']+=1;continue
        ok(420000<=amount<=620000 and amount+2*flat<=min(cash//10,820000))
        why,k,r=observed(x,j,entry,length)
        busy=k
        audit[why]+=1
        if why=='no_entry':continue
        if why=='unpriced':
            gap={'symbol':x.syms[j],'decision':mark(i),'entry':mark(entry),'unknown':mark(k),'amount':amount}
            break
        ok(why in ('stop','time')and entry<=k<b and (not trace or trace[-1][3]<mark(i)))
        change=m.cost(amount,r,bp,flat)
        cash+=change
        peak=max(cash,peak)
        draw=max(draw,peak-cash)
        trace.append([mark(i),x.syms[j],mark(entry),mark(k),why,amount,change,cash,m.cost(amount,r,0,0)-change])
    assets=collections.Counter()
    months=collections.Counter()
    for t in trace:
        assets[t[1]]+=t[6]
        months[iso(t[3])[:7]]+=t[6]
    net=cash-m.START
    ok(net==sum(assets.values())==sum(months.values()) and len(trace)==audit['time']+audit['stop'])
    omit=lambda v:None if gap else net-max([0]+list(v))
    return dict(arm=arm,period=span,start=start,end=end,delay=delay,cost=label,
        n=len(trace),wins=sum(t[6]>0 for t in trace),gap=gap,net=None if gap else net,closed=net,draw=draw,
        fees=sum(t[8]for t in trace),without_sale=omit(t[6]for t in trace),without_asset=omit(assets.values()),
        without_month=omit(months.values()),btc=buying(x,a,b,delay,bp,flat),btc_endpoints=buying(x,a,b,delay,bp,flat,False),audit=dict(audit),
        assets=dict(assets),months=dict(months),sales=trace)
def test_arm(arm,doc,features):
    x=Tape(doc)
    selected=choose(features,arm)
    call=lambda a,b,t,c,label:path(x,selected,arm,a,b,t,c,label)
    full=[call('2018-02','2020-01',wait,fee,'all')for wait in (1,2)for fee in CASES]
    halves=[call(u,v,1,CASES[0],'year')for u,v in [('2018-02','2019-01'),('2019-01','2020-01')]]
    months=[call(u,v,1,c,'month') for u,v in zip(MONTHS[1:],MONTHS[2:]+('2020-01',))for c in CASES[:2]]
    ok(len(full)+len(halves)+len(months)==56)
    return dict(arm=arm,name=LABELS[arm-1],selected=selected,all=full,years=halves,monthly=months)
def evaluate(records,quality):
    out=[]
    good=lambda n:n is not None and n>0
    checks={}
    for actor in records:
        k=actor['arm']
        ok(k not in checks and 1<=k<=15)
        checks[k]={}
        for v in actor['all']:
            pair=(v['delay'],v['cost'])
            ok(pair not in checks[k]and v['arm']==k)
            checks[k][pair]=v
        ok(set(checks[k])=={(d,z[0])for d in (1,2)for z in CASES})
    ok(set(checks)==set(range(1,16)))
    for actor in records:
        k=actor['arm']
        ref=checks[k][1,'standard']
        def beat(z):
            row=checks[k][z,'standard']
            base=checks[10][z,'standard']
            return row['net']is not None and base['net']is not None and row['net']>base['net']
        conditions=dict(coverage=quality,closed=ref['net']is not None and ref['n']>=100,
                 both_years=all(good(y['net'])for y in actor['years']),
                 cost_and_delay=all(good(checks[k][d,b]['net'])for d in (1,2)for b in ('standard','stress')),
                 resilient=all(good(ref[h])for h in ('without_sale','without_month','without_asset')),
                 above_btc=all(checks[k][d,'standard']['net']is not None and checks[k][d,'standard']['btc']is not None and
                    checks[k][d,'standard']['net']>checks[k][d,'standard']['btc']for d in (1,2)),
                 above_reference_if_primary=k!=13 or (beat(1)and beat(2)))
        out.append(dict(arm=k,tests=conditions,research_only=all(conditions.values()),
             net=ref['net'],n=ref['n'],higher=checks[k][1,'stress']['net'],lower=checks[k][1,'lower']['net'],
             no_cost=checks[k][1,'zero']['net'],later_entry=checks[k][2,'standard']['net'],
             years=[q['net']for q in actor['years']],without_symbol=ref['without_asset'],btc=ref['btc'],
             gap=ref['gap'],first_issue=next((key for key,v in conditions.items()if not v),None),
             complete_months=sum(q['net']is not None and q['cost']=='standard'for q in actor['monthly'])))
    return out
