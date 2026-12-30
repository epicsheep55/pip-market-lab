"""Reconcile both hypothetical trial ledgers. Run offline from Pip Lab."""
from pathlib import Path
from hashlib import sha256
from itertools import product
import math,json,sys
F=Path(__file__).resolve().parent
REF=F.parent/'teams/pilot_math/Reference.json'
def digest(p):return sha256(p.read_bytes()).hexdigest()
def keep(p,b):
    if not p.exists():
        with p.open('xb') as w:w.write(b)
    assert p.read_bytes()==b
def agree(A,B):
    assert A['scope']=='PIP-276 invented contrasts, no cash collected'
    assert B['qualified'] is False and B['real_clients']==0 and B['observed_revenue'] is None
    assert B['first_two_month_receipts']==[0,0] and B['one_time_launch_hours_excluded']==10
    modes={'persistent':(6,6,.3),'short':(3,3,1),'full':(6,6,2),'nonpayer':(6,5,2)}
    cases=set(product(modes,(500,2000,5000,10000,20000),(8,10,11,12,13,15)))
    ref={(r['active'],r['paying'],r['starts'],r['n'],r['treatment_pct']):r for r in B['rows']}
    assert len(ref)==len(B['rows'])==len(A['grid'])==len(cases)==120
    err=[]; extra=[]
    def diff(x,y):
        if type(y)==dict:
            assert type(x)==dict and set(x)==set(y)
            for k in y:diff(x[k],y[k])
        elif type(y) in (float,int):
            assert type(x) in (float,int) and math.isfinite(x) and abs(y-x)<1e-6
            err.append(abs(y-x))
        else:
            assert x==y and type(x)==type(y);err.append(0)
    for a in A['grid']:
        m,n,p=[a[k]for k in ('mode','per_side','treatment_pct')]
        assert (m,n,p) in cases;cases.remove((m,n,p))
        live,paid,starts=modes[m];r=ref.pop((live,paid,starts,n,p))
        e=r['extra_required'];emin=r['extra_required_lower']
        b=dict(mode=m,per_side=n,treatment_pct=p,active=live,paying=paid,starts=starts,
            control=n//10,treated=n*p//100,observed_extra=n*(p-10)//100,
            change_pp=p-10,lower_pp=r['lower_pp'],lower_extra=r['lower_pp']*n/100,
            trials_month=2*n*live,hours=r['hours'],labor=r['labor'],
            need_fee=r['gross_required_per_payer'],need_extra=e,need_lift_pp=e*100/n)
        for source,key,cut in [('point_','point',e),('lower_','conservative',emin)]:
            view={k:r[source+v] for k,v in zip(('client_gain','one_fee','received','net','at_goal'),('contribution','fee','cash','surplus','passes'),strict=True)}
            view['margin']=view['net']-4000
            assert (view['net']>=4000)==view['at_goal']==(a['observed_extra']>=cut)
            b[key]=view
        diff(a,b)
        extra.append(emin)
    assert not ref and not cases and len(err)==3600
    return dict(count=len(err),maximum_error=max(err),needed_strict=extra,
        passed={v:sum(t[v]['at_goal']for t in A['grid'])for v in ('point','conservative')})
def report():
    doc=F/'Cases.json';seal=F/'Seal.json'
    assert digest(doc)=='097de6d0bea3a6bdaaccc1856e30b85cd62a50896690fd3ed28642d986e4b796'
    assert digest(REF)=='04a312a690be51da457925498da84bf0f08e0416a728e5282bf497abbb0c55ee'
    for key,pin in json.loads(seal.read_bytes())['files'].items(): assert digest(F/key)==pin
    a=json.loads(doc.read_bytes());b=json.loads(REF.read_bytes())
    assert a['frozen']==digest(seal) and b['source_sha256']==digest(F/'Plan.md')
    v=agree(a,b)
    v.update(cases=digest(doc),reference=digest(REF),code=digest(Path(__file__)),status='illustrative only')
    keep(F/'Checked.json',(json.dumps(v,indent=1,sort_keys=True)+'\n').encode())
    print(digest(F/'Checked.json'),v['count'],v['maximum_error'],v['passed'])
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    report()
