"""Archive one digest per cumulative period, never per-row data."""
from dataclasses import asdict
import math,hashlib
import field_set as sub
from field_set import core,BASE,safe,need,time,raw,read,dump,sha,save,HERE,sys
METHOD='1bb25bf54f77b5b5e5051283f66fa79ae96b2263d4841d236fc1afcefd19470f'
PIN=BASE/'Consistency.json'
def method():
    need(sha(raw(sub.PLAN))==METHOD)
    need(dump(sub.terms())==dump(read(raw(sub.PLAN))['terms']))
    return dict(supplement=METHOD,script=sha(raw(HERE/'field_chain.py')),start=core.BEGIN,
        rule='Verify counts and the ordered accepted public review inputs again at each checkpoint. Compare all earlier aggregate fingerprints. Exclude unaccepted rows and private data.')
def aggregate(rows,why):
    h=hashlib.sha256(b'Pip public reader set 1\n')
    n=0;previous=None
    for r in rows:
        k=(r.at,r.cycle,r.coin.mint)
        need(previous is None or previous<k)
        previous=k
        body=dump([r.at,r.cycle,asdict(r.coin),sorted(r.signals),why[r.cycle,r.coin.mint]])
        h.update(len(body).to_bytes(8,'big'));h.update(body)
        n+=1
    return dict(n=n,fingerprint=h.hexdigest())
def compare(h,pin):
    need(h in core.ENDPOINTS and sha(raw(PIN))==pin)
    z=read(raw(PIN))
    need(z['at']<core.BEGIN and z['method']==method())
    safe();done=core.deployed()
    need(time.time()>=core.BEGIN+h*3600+60)
    ctx=core.w.connect()
    rows,issues,why=ctx[0].main.sample(core.BEGIN,core.BEGIN+h*3600)
    ref=ctx[0].ref;identity=read(raw(core.LOCK))['prior']
    x=dict(h=h,method=pin,windows={})
    for t in core.ENDPOINTS:
        if t>h:break
        p=BASE/f'after-{t}.json'
        if not p.exists()and t<h:
            need(not (BASE/f'identical-{t}.json').exists());continue
        o=raw(p);v=read(o)
        detail=raw(BASE/f'fields-{t}.json');u=read(detail)
        need(u['original']==sha(o)and u['method']==METHOD)
        need(v['at']==done and v['start']==core.BEGIN and v['pin']==sub.MAIN and v['end']==core.BEGIN+t*3600)
        if h==t:need(v['issues']==issues)
        group=[r for r in rows if r.at<v['end']]
        pool=[r for r in group if core.mark(ref,r)==identity]
        for k,items in [('whole',group),('pool',pool)]:
            need(sub.measure(items,why,ctx,t,v[k])==u[k])
        record=dict(**aggregate(group,why),release=sha(detail))
        if t<h:
            past=read(raw(BASE/f'identical-{t}.json'))
            need(past['method']==pin and past['h']==t and past['windows'][str(t)]==record,'previous cohort changed')
        x['windows'][str(t)]=record
    safe()
    f=BASE/f'identical-{h}.json'
    if not f.exists():save(f,x)
    need(raw(f)==dump(x))
    print('Checked identical public cohorts',list(x['windows']),sha(raw(f)))
def lock():
    need(time.time()<core.BEGIN)
    print('method',save(PIN,dict(at=time.time(),method=method())))
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:lock()
    elif len(sys.argv)==3:compare(int(sys.argv[1]),sys.argv[2])
    else:raise SystemExit(2)
