"""Supplemental aggregate counts for the original reader comparison."""
import compare_installed as core
from common import HERE,need,save,read,sha,dump,raw,safe,sys,time,math
MAIN='df214fd881ed634e6ee317eb3ed9580133f3efc532fd52d73bd04b89943de0ef'
FILE='b7c33142735078f8f1ac0b483abbfda1398b13488c6fa54d77cc89b0742cfb5e'
BASE=core.BASE
PLAN=BASE/'Availability.json'
KEYS=('contract_safe','mint_disabled','freeze_disabled','top10_pct','largest_pct','lp_locked_pct')
def terms():
    need(sha(raw(core.LOCK))==MAIN and sha(raw(HERE/'compare_installed.py'))==FILE)
    return dict(primary=MAIN,source=FILE,files={k:sha(raw(HERE/k))for k in ['Evidence.md','field_set.py']},
         start=core.BEGIN,hours=core.ENDPOINTS,version=core.TARGET)
def flag(i,v):
    return type(v)is bool if i<3 else type(v)in(int,float)and 0<=v<=100 and math.isfinite(v)
def point(c,t,ref):
    tags=[flag(i,getattr(c,k))for i,k in enumerate(KEYS)]
    state='absent'if c.audit_at is None else 'fresh'if ref.fresh(c.audit_at,t,120)else 'late'
    return state,tags
def measure(rows,why,ctx,hours,record):
    need(core.one(rows,why,ctx)==record,'primary counts changed')
    ref=ctx[0].ref
    table={k:[0]*7 for k in ('fresh','late','absent')};gaps=[0]*6;bins=[0]*(hours*4)
    both=[];chart=[]
    for row in rows:
        slot=int((row.at-core.BEGIN)//900)
        need(core.BEGIN<=row.at<core.BEGIN+3600*hours and 0<=slot<len(bins))
        bins[slot]+=1
        state,tags=point(row.coin,row.at,ref)
        table[state][sum(tags)]+=1
        for i,b in enumerate(tags):gaps[i]+=int(not b)
        if state=='fresh'and all(tags)and {'RUG_GUARD','MACRO_CHIEF'}.issubset(row.signals):
            both.append(row)
            if ref.entry_signal(row.coin)[0]==ref.ENTRY_READY:chart.append(row)
    def priced(items):return core.one(items,why,ctx).get('price_pair',0)
    need(sum(gaps)==sum((6-i)*v for k in table.values()for i,v in enumerate(k)))
    need(sum(bins)==record['n']and table['fresh'][6]==record.get('fields',0))
    return dict(table=table,gaps=gaps,bins=bins,together=priced(both),with_chart=priced(chart))
def sample(hours,pin):
    need(sha(raw(PLAN))==pin and hours in core.ENDPOINTS)
    meta=read(raw(PLAN))
    need(meta['at']<core.BEGIN and dump(meta['terms'])==dump(terms()))
    a=core.BEGIN;b=a+3600*hours
    need(time.time()>=b+60)
    h=raw(BASE/f'after-{hours}.json');v=read(h)
    safe()
    need(v['h']==hours and v['pin']==MAIN and v['start']==a and v['end']==b and v['at']==core.deployed())
    ctx=core.w.connect();ref=ctx[0].ref
    rows,issues,why=ctx[0].main.sample(a,b)
    need(v['issues']==issues)
    identity=read(raw(core.LOCK))['prior']
    pool=[z for z in rows if core.mark(ref,z)==identity]
    x=dict(h=hours,method=pin,original=sha(h),whole=measure(rows,why,ctx,hours,v['whole']),
           pool=measure(pool,why,ctx,hours,v['pool']),prior={})
    for t in core.ENDPOINTS:
        if t>=hours:break
        p=BASE/f'fields-{t}.json'
        x['prior'][str(t)]=sha(raw(p))if p.exists()else None
        if p.exists():
            old=read(raw(p));need(old['method']==pin and old['h']==t)
            for name in ('whole','pool'):need(old[name]['bins']==x[name]['bins'][:t*4])
    safe()
    p=BASE/f'fields-{hours}.json'
    if not p.exists():save(p,x)
    need(raw(p)==dump(x))
    print('fields',hours,sha(raw(p)))
    for name in ('pool','whole'):
        r=x[name];print(name,r['table'],'absent by field',r['gaps'],'intervals',sum(z>0 for z in r['bins']),'same review',r['together'],r['with_chart'])
def freeze():
    need(time.time()<core.BEGIN)
    print('method',save(PLAN,dict(terms=terms(),at=time.time())))
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==3:sample(int(sys.argv[1]),sys.argv[2])
    else:raise SystemExit(2)
