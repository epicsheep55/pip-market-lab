"""Mixed-origin quote ownership, staggered expiry and copied source comparison."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from harness import *

def static():
    def inventory(root):
        return {p.relative_to(root).as_posix():sha(p.read_bytes()) for p in root.rglob('*.py') if p.is_file()}
    old=inventory(BASE)
    changed=inventory(AFTER)
    altered=sorted(k for k in old if old[k]!=changed.get(k))
    new=sorted(changed.keys()-old.keys())
    assert altered==sorted([F,P])
    assert new==['tests/test_anchor_precision.py','tests/test_discovery_collision.py']
    def untouched(root,name):
        md=ast.parse(source(root,name))
        if name==P:
            md.body=[n for n in md.body if getattr(n,'name',None)!='_usdc_leads']
        else:
            for n in md.body:
                if type(n)is ast.ClassDef and n.name=='MarketFeeds':
                    n.body=[q for q in n.body if getattr(q,'name',None)!='_market']
            if root==AFTER:
                imports=[n for n in md.body if type(n)is ast.ImportFrom and n.module=='data.jupiter_leads'
                    and [(x.name,x.asname)for x in n.names]==[('_market','_jupiter_market'),('_usable','_jupiter_usable')]]
                assert len(imports)==1
                md.body.remove(imports[0])
        return sha(ast.dump(md).encode())
    for n in (F,P):assert untouched(BASE,n)==untouched(AFTER,n)
    return dict(python_files_before=len(old),changed=altered,added=new,
                inventory_sha_before=sha(json.dumps(old,sort_keys=True).encode()),
                inventory_sha_after=sha(json.dumps(changed,sort_keys=True).encode()),
                verified_unchanged_source={n:old[n]for n in [J,D,'data/migration.py','data/market_checks.py',
                         'agents/market.py','agents/proof.py','core/pipeline.py','live/routes.py']},
                revised={k:changed[k] for k in altered+new})

async def probe(root,expired):
    e=load(root)
    mints=listings(30)
    ray={m:'R'+m[1:] for m in mints}
    pump={m:'P'+m[1:]for m in mints}
    clock=N(t=100)
    e.time.monotonic=lambda:clock.t
    exact=lambda c:c.mint in pump and c.pair==pump[c.mint] and c.dex_id=='pumpswap' and c.quote_mint==U
    e.MarketFeeds._market.__globals__['canonical_pump_address']=exact
    e.Pop.reprice.__globals__['canonical_pump_address']=exact
    route=e.Ray(ids=tuple(ray.items()),at=T,until=102 if expired=='primary'else 200)
    pop=e.Pop(ids=mints[:15],at=T,until=102 if expired in ('popular','both')else 200)
    ctx=e.PublicContext(_expires=102 if expired in ('flow','both')else 200,flow_ids=mints)
    async def fetch_none(key):return [],'none'
    def fixed(x):
        async def discover(fetch,enabled):return x
        return N(discover=discover)
    async def all_return(*steps):
        result=await gathered(*steps)
        if clock.t==101:clock.t=102
        return result
    e.asyncio.gather=all_return
    batches=[]
    async def quote(keys):
        batches.append(tuple(keys))
        clock.t=101
        reply={}
        for i,m in enumerate(keys):
            z=replace(fake(e,'valid'),mint=m,pair=pump[m])
            # Seven settings repeated in both independent sources. First is healthy.
            k=i%15
            if k==1:z=replace(z,pair=pump[mints[(i+1)%30]])
            if k==2:z=replace(z,quote_mint=W)
            if k==3:z=replace(z,observed_at=T-121)
            if k==4:z=replace(z,age_minutes=9)
            if k==5:z=replace(z,dex_id='raydium',pair=ray[m])
            if k==6:z=replace(z,volume_5m=10)
            if k==7:continue
            if k==8:z=replace(z,mint=mints[(i+1)%30])
            if k==9:z=replace(z,dex_id='unknown')
            if k==10:z=replace(z,pair=ray[m],dex_id='raydium',quote_mint=W)
            if k==11:z=replace(z,sells_5m=0)
            if k==12:z=replace(z,liquidity_usd=24999)
            if k==13:z=replace(z,price=0)
            reply[m]=z
        return reply,'ok'
    a=e.MarketFeeds()
    a.client=ctx;a.scan_epoch=None;a._resting_reviews={};a._quiet_leads={};a._watched={}
    a._watch_poll=None;a.launches=N(due=lambda *args:[],pending=());a._discover=fetch_none;a._gecko=fetch_none
    a._direct=fixed(route);a._popular=fixed(pop);a.direct_enabled=True
    a._fetch=never;a._jupiter_ids=never;a._quotes=quote;a.funded_search=True;a.search_sol_price=60;a.reviewed={}
    found,_=await a._market([])
    j=set() if expired in ('popular','both')or root==BASE else {0,14}
    f=set() if expired in ('flow','both')or root==BASE else {15,29}
    r=set() if expired=='primary'else {5,20}
    assert batches==[mints],len(batches)
    assert {mints.index(m)for m in found}==j|f|r,(expired,root.name,[mints.index(m)for m in found])
    assert {mints.index(m)for m in a._watched}==j|f|({6}if j else set())
    assert {mints.index(m)for m,w in a._watched.items() if w.warming_only}==({6}if j else set())
    assert all(c.mint==m and (exact(c) or (c.dex_id=='raydium'and c.pair==ray[m]and c.quote_mint==U))for m,c in found.items())
    return dict(sent=len(mints),batches=len(batches),forwarded=len(found),new_jupiter=len(j),new_flow=len(f),exact_ray=len(r),watched=len(a._watched))

if __name__=='__main__':
    evidence=dict(static=static(),script=sha(Path(__file__).read_bytes()),harness=sha((HERE/'harness.py').read_bytes()),
                  mixed={name:{who:sync(probe(root,name))for who,root in [('baseline',BASE),('revision',AFTER)]}
                         for name in ('none','primary','popular','flow','both')})
    prior=json.loads((HERE/'attempt01.json').read_bytes())
    assert not prior['issues'] and all(prior['sources'][n]==evidence['static']['revised'][n]for n in (P,F))
    evidence['pair_cases']=len(prior['synthetic'])
    evidence['changes']=len(prior['changed'])
    evidence['attempt01_sha256']=sha((HERE/'attempt01.json').read_bytes())
    evidence['cache_limit']='ID already cached can persist past seven days. This was unchanged and explicitly excluded from the precision repair.'
    data=(json.dumps(evidence,indent=2,sort_keys=True)+'\n').encode()
    target=HERE/'receipt.json'
    if target.exists():assert target.read_bytes()==data
    else:
        with target.open('xb')as out:out.write(data)
    print(sha(data),evidence['static']['python_files_before'],evidence['mixed'])
