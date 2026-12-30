"""PIP-387 offline fixtures, including adversarial cases. No market reader is invoked."""
import hashlib,json,runpy,sys,itertools
from pathlib import Path
F=Path(__file__).resolve().parent
PIN='ffc75c783aec63226906553af2db9ba8dbaadd6a38357e66cd217a7b74ecf829'
def load():
    p=F/'collect.py'
    assert p.resolve()==p and hashlib.sha256(p.read_bytes()).hexdigest()==PIN
    return runpy.run_path(str(p))
def inspect():
    m=load()
    run,score=m['simulation'],m['review']
    start=m['START']
    def item(i,sec,**kw):
        v=dict(i=i,cycle=i,at=start+sec,asset=10,pool=20,principal=500000,migration_at=start+sec,
               confirmed=True,covered=True,dex=True,same_mint=True,same_pool=True,source=True,
               migration=True,rug=False,macro=False,quote=False,quote_reason='absent',macro_reason='blocked',
               inferred='blocked',base='USDC',impact_kind='none',side='either',route_also=False,
               exit_skipped=False,band=None,fee=30000,back=None)
        v.update(kw)
        v['veto']=not (v['rug'] and v['macro'])
        if v['back'] is not None:
            p=v['principal']
            v.update(quote=True,amount=p,threshold=(95*p+99)//100+2*v['fee'],ceiling=(20*v['back']-19*p)//40)
        return v
    def check(a,*hidden,reject=True):
        original=json.dumps(a,sort_keys=True)
        x=run(a)
        assert x['hidden_indices']==list(hidden) and x['reject_delay'] is reject
        assert not x['changed_live_rule'] and x['new_sales']==0 and not x['approval_granted']
        assert json.dumps(a,sort_keys=True)==original
        return x
    a=item(0,0)
    check([a])
    check([a,item(1,0),item(2,119.999),item(3,120),item(4,121),item(5,240)],1,2,4,reject=False)
    check([a,item(1,20,principal=500001),item(2,25,pool=21),item(3,26,asset=11),item(4,27)],4,reject=False)
    check([a,item(1,30,rug=True)],1)
    check([a,item(1,30,back=410000)],1)
    check([a,item(1,30,rug=True,macro=True)],1)
    check([item(0,0,rug=True,macro=True),item(1,1),item(2,121,rug=True,macro=True),item(3,122)])
    v=check([item(0,0,rug=True),item(1,60,rug=True,macro=True)],1)
    assert v['hidden']['first_preliminary']==0 and v['hidden']['risk']==1
    q=check([item(0,0,back=480000),item(1,1,back=480000),item(2,2,back=480001)],1,2)
    assert q['all']['first_price']==2 and q['hidden']['first_price']==1 and q['changed_hidden']==1
    check([a,item(1,30,rug=True,migration_at=start-61)],1,reject=False)
    check([a,item(1,30,rug=True,migration_at=start-60)],1)
    check([a,item(1,30,rug=True,migration_at=start+31)],1,reject=False)
    gaps=(0,1,60,119,120,121)
    count=0
    for delta in itertools.product(gaps,repeat=3):
        for approved in itertools.product([True,False],repeat=4):
            at=0
            anchor=None
            decisions=[]
            dropped=[]
            for j,(step,ok) in enumerate(zip((0,*delta),approved,strict=True)):
                at+=step
                decisions.append(item(j,at,rug=ok,macro=ok))
                if anchor is not None and at-anchor<120:dropped.append(j)
                else:anchor=None if ok else at
            test=not dropped or any(approved[j] for j in dropped)
            check(decisions,*dropped,reject=test)
            count+=1
    assert count==3456
    base=[item(j,60*j) for j in range(15)]
    base[1]=item(1,60,rug=True,macro=True,principal=420000)
    base[2]=item(2,120,rug=True,macro=True,back=535000)
    test=score(base)
    assert test['first']==1 and test['qualified']==[1,2] and test['first_50'] is False and test['first_usable'] is False
    assert test['guard50']['usable']==1 and test['all']['approved']==2
    assert test['live_authority'] is False and test['verified_trades']==0
    checks=0
    for p in [420000,500000,500001,820000]:
        for fee in [0,1,10000,30000]:
            floors=[(p*95+99)//100+2*x for x in [0,fee]]
            for b in set(z+j for z in floors for j in [-1,0,1]):
                a=base.copy()
                a[2]=item(2,120,rug=True,macro=True,back=b,principal=p,fee=fee)
                x=score(a)['comparisons'][0]
                assert x['pass_zero']==(b>=floors[0]) and x['pass_charged']==(b>=floors[1])
                checks+=1
    bad=0
    for rows in ([],base[2:],base[:-2],base[:4]+base[7:],
                 [dict(a,at=a['at']-1)if a['i']==0 else a for a in base],
                 [dict(a,at=start+900)if a['i']==14 else a for a in base],
                 [dict(a,asset=20)for a in base],
                 [dict(a,veto=True)for a in base],
                 [dict(a,cycle=1)for a in base],
                 [dict(a,threshold=1)for a in base],
                 [dict(a,ceiling=1)for a in base],
                 [dict(a,amount=1) for a in base]):
        try:score(rows)
        except AssertionError:bad+=1
        else:raise AssertionError('Invalid sample accepted')
    assert bad==12
    return dict(program=PIN,synthetic=True,repeated_paths=count,individual_sequences=12,threshold_examples=checks,
                rejected_invalid_samples=bad,first_selection=1)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    out=(json.dumps(inspect(),indent=2,sort_keys=True)+'\n').encode()
    path=F/'Fixtures.json'
    if sys.argv[1:]==['seal']:
        with path.open('xb') as q:q.write(out)
    else:assert sys.argv[1:]==['verify'] and path.read_bytes()==out
    print(hashlib.sha256(out).hexdigest())
