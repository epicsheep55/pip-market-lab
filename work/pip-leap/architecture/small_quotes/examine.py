"""Offline release of closed pricing windows, with a separately verified public vote reference."""
from records import *
import sys,statistics
OUTPUT=HERE/'released'
def summarize(seq):
    x=sorted(F(v)for v in seq if v is not None)
    def mean(s):return str(sum(s,F(0))/len(s))if s else None
    return dict(n=len(x),positive=sum(v>0 for v in x),mean=mean(x),
       median=str(statistics.median(x))if x else None,without_best=mean(x[:-1]))
def usable(event,j):
    if not event or event['state']=='halted'or len(event['legs'])<=j:return None
    row=event['legs'][j]
    return row if row['q']['eligible']else None
def describe(event):
    return dict(status=event['state'],reason=event['reason'],requests=len(event['sent']),
         measured=[r['q']['action']for r in event['legs']],impacts=[r['q']['impact']for r in event['legs']])if event else dict(
         status='missing',reason='no reading',requests=0,measured=[],impacts=[])
def price_row(i,opening,later,public):
    buy=usable(opening,0)
    a=usable(opening,1)
    b=usable(later,0)
    for leg in (a,b):
        if leg:check(buy and leg['q']['amount']==buy['q']['floor'],'different lot')
    dt=b['end']-a['end']if a and b else None
    pair=dt is not None and 1080<=dt<=1320
    def amount(leg,key='floor'):return leg['q'][key]if leg else None
    x,y=amount(a),amount(b)
    u,v=amount(a,'out'),amount(b,'out')
    def difference(k,j):return str(F(100*(j-k),PRINCIPAL))if pair else None
    def label(leg):return leg['q']['venue']['labels']if leg else None
    scenarios=[]
    for f in FEE:
        for d in STORAGE:
            cost=scenario(x,y,d,f)
            cost['bounds']=all(cost[k]for k in ('base_ok','gap','stop'))if x is not None else None
            cost['stated_now_cents']=scenario(u,v,d,f)['now_cents']
            cost['stated_later_cents']=scenario(u,v,d,f)['later_cents']
            scenarios.append(cost)
    return dict(index=i,asset=COINS[i],block=i//2,planned=[slot(i,s)for s in STAGES],
          open=describe(opening),later=describe(later),public=public,lot=amount(buy),
          first_end=a['end']if a else None,last_end=b['end']if b else None,
          first=x,last=y,initial_stated=u,later_stated=v,gap_seconds=dt,paired=pair,
          change=difference(x,y),stated_change=difference(u,v),
          same_labels=label(a)==label(b)if pair and label(a)and label(b)else None,scenarios=scenarios)
def totals(rows):
    check(len(rows)<=12 and [r['index']for r in rows]==list(range(len(rows))),'rows')
    pairs=[r for r in rows if r['paired']]
    y=[r for r in rows if r['last']is not None]
    def counts(field):return sum(r[field]is not None for r in rows)
    def coverage(s):return dict(assets={a:sum(r['asset']==a for r in s)for a in sorted(set(COINS))},
        blocks=[sum(r['block']==k for r in s)for k in range(6)])
    cases=[]
    for j,(f,d)in enumerate((f,d)for f in FEE for d in STORAGE):
        z=[r['scenarios'][j]for r in rows]
        check(all(c['fee']==f and c['storage']==d for c in z),'order')
        z0=scenario(None,None,d,f)
        cases.append(dict(fee=f,storage=d,needed=z0['needed'],locked=z0['deposit_cents'],fees=z0['both_fees_cents'],
            bound_clear=sum(c['bounds']is True for c in z),now=summarize(c['now_cents']for c in z),
            later=summarize(c['later_cents']for c in z),
            paired_only=summarize(r['scenarios'][j]['later_cents']for r in pairs),
            within_bounds=summarize(c['later_cents']for c in z if c['bounds']),
            stated=summarize(c['stated_later_cents']for c in z)))
    return dict(planned=12,closed=len(rows),requests=sum(r[k]['requests']for k in STAGES for r in rows),
        lots=counts('lot'),immediate=counts('first'),later=counts('last'),complete=len(pairs),
        later_coverage=coverage(y),paired_coverage=coverage(pairs),cases=cases,
        timing=summarize(r['change']for r in rows),stated_timing=summarize(r['stated_change']for r in rows),
        public_both=sum(r['public'].get('both')is True for r in rows),
        public_known=sum(r['public'].get('both')is not None for r in rows))
def match(i,packets):
    from rule import check_row
    result={'pair':COINS[i]+'USDT','both':None,'decision':None,'entry':None}
    sessions=[]
    for j,key in enumerate(('decision','entry'),1):
        snapshot=packets.get(4*i+j)
        if not snapshot or snapshot['state']!='ready':continue
        items=snapshot['rows'][COINS[i]]
        if len(items)!=1:continue
        row=items[0]
        try:clear=check_row(row,COINS[i],snapshot['as_of'],snapshot['received'])
        except (KeyError,TypeError,ValueError,ArithmeticError):continue
        sessions.append(snapshot['started'])
        result[key]={'at':row['at'],'yes':row['yes'],'wait':row['waiting'],'clear':clear,'passed':row['passed']}
    if len(sessions)==2 and sessions[0]==sessions[1]and result['entry']['at']>result['decision']['at']:
        result['both']=result['entry']['passed']and result['decision']['passed']
    return result
def public_inputs(n,clock):
    f=HERE.parent/'delay'
    seal=parse(safe(f/'Design.json'))
    for name in ('rule.py','sample_one.py','settle.py'):
        check(sha(safe(f/name))==seal['terms']['files'][name],'changed dependency')
    if str(f)!=sys.path[0]:sys.path.insert(0,str(f))
    import settle as s
    check(s.HERE==f,'source')
    path=s.RELEASED/f'quarter-{n:02d}.json'
    if not path.exists():return None,{}
    raw=safe(path,4000000)
    check(raw==enc(s.release(n,FIXED,clock)),'source release')
    return sha(raw),{k:s.verified_record(k,s.get(s.path_at(k)),FIXED)
         for k in range(4*n)if k%4 in(1,2)and s.path_at(k).exists()}
def result(n,pin,clock):
    verify(pin)
    check(type(n)is int and 1<=n<=12 and finite(clock)and clock>=slot(n-1,'later')+120,'not closed')
    inputs,packets=public_inputs(n,clock)
    files={}
    stop=False
    rows=[]
    for i in range(n):
        pair=[]
        for stage in STAGES:
            event=load(i,stage,pin)
            if event:
                check(not stop and event['when']<=clock,'stopped')
                stop=event['state']=='halted'
            for mark in (False,True):
                p=filename(i,stage,mark)
                files[p.name]=sha(safe(p))if event else None
            pair.append(event)
        rows.append(price_row(i,*pair,match(i,packets)))
    return dict(pin=pin,through=n,public=inputs,files=files,halted=stop,rows=rows,summary=totals(rows))
def release(n,pin):
    now=time.time()
    out=result(n,pin,now)
    OUTPUT.mkdir(exist_ok=True)
    check(OUTPUT.resolve()==OUTPUT,'redirect')
    for k in range(1,n+1):
        p=OUTPUT/f'comparison-{k:02d}.json'
        if k==n and not p.exists():once(p,out)
        if p.exists():
            check(safe(p,2000000)==enc(out if k==n else result(k,pin,now)),'prior changed')
    z=out['summary']
    print(n,sha(enc(out)),'halt',out['halted'],'requests',z['requests'],'lots',z['lots'],'complete',z['complete'],'public both',z['public_both'])
    print('timing',z['timing'],'primary',z['cases'][0]['later'])
    return out
if __name__=='__main__':
    check(len(sys.argv)==3)
    release(int(sys.argv[1]),sys.argv[2])
