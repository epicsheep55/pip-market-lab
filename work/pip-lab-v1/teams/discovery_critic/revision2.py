"""PIP-87 second seal. Preserve the first independent review and retest watch histories."""
from pathlib import Path
from hashlib import sha256
from dataclasses import replace
from types import SimpleNamespace as N
import sys,json
HERE=Path(__file__).resolve().parent
V1=HERE.parent/'discovery_repair'/'scratch'
V2=V1.parent/'revision2'/'scratch'
sha=lambda b:sha256(b).hexdigest()
manifest=(V2.parent/'both.json').read_bytes()
diff=(V2.parent/'increment.diff').read_bytes()
assert sha(manifest)=='a5cb8a5bfdfb98186fb8eb8862f5902444e425cb0f1abf3775ada2b73e0804ae'
assert sha(diff)=='343852e7282bda094bb1491e5a292ed00f37688a7b21a1da4b91c195d1af3b6b'
sources=json.loads(manifest)
pykeys={n for n in sources if n.endswith('.py')}
assert {p.relative_to(V2).as_posix()for p in V2.rglob('*.py')}==pykeys
assert all(sha((V2/k).read_bytes())==sources[k]for k in pykeys)
files=sorted(k for k in pykeys if sha((V1/k).read_bytes())!=sources[k])
assert files==['data/feeds.py','tests/test_discovery_collision.py']
needle=b'attempted = set(mints).union(watch, top_quotes, quiet, flow_ids)'
first=(V1/files[0]).read_bytes()
assert first.count(needle)==1 and first.replace(needle,needle[:-1]+b', observed)')==(V2/files[0]).read_bytes()
sys.path.insert(0,str(HERE))
import harness as h
def local(name):
    source=HERE/(name+'.py')
    scope={'__name__':name,'__file__':str(source)}
    exec(compile(source.read_bytes(),str(source),'exec'),scope)
    return N(**scope)
audit=local('audit')
probe=local('mixed').probe
def sequence(env,warm,expect_bug):
    now=N(s=0)
    env.time.time=lambda:h.T+now.s
    env.time.monotonic=lambda:100+now.s
    active=h.fake(env,'valid')
    initial=h.fake(env,'weak') if warm else active
    s=env.MarketFeeds()
    s.client=env.PublicContext(flow_ids=(h.M,),_expires=220)
    s.scan_epoch=None;s._resting_reviews={};s._quiet_leads={};s._watched={};s._watch_poll=None
    s.launches=N(due=lambda *args:[],pending=())
    s.direct_enabled=True;s.funded_search=True;s.search_sol_price=60;s.reviewed={}
    async def empty(key):return [],'none'
    async def direct(fetch,enabled):
        return env.Ray(ids=((h.M,h.R),),at=h.T,until=200)if now.s<=60 else env.Ray()
    async def popular(fetch,enabled):return env.Pop()
    s._discover=empty;s._gecko=empty;s._direct=N(discover=direct);s._popular=N(discover=popular)
    s._fetch=h.never;s._jupiter_ids=h.never
    calls=[]
    async def quotes(mints):
        assert mints==[h.M]
        calls.append(now.s)
        if now.s==0 or now.s==30:return {h.M:initial},'initial or echo'
        if now.s==60:return {h.M:replace(active,observed_at=h.T+60)},'fresh'
        return {},'no response'
    s._quotes=quotes
    assert env.MAX_AGE==120 and env.WATCH_INTERVAL==30 and env.WATCH_TTL==1500
    ticks=[]
    for t in [0,5,11,19,29,30,31,59,60,61,89,90,120,150,180,181,209,1499,1500]:
        now.s=t
        if t>60:s.client=env.PublicContext()
        found,_=h.sync(s._market([]))
        w=s._watched.get(h.M)
        attempted=t in calls
        assert bool(found)==(t==60 or (t==0 and not warm)),(t,found)
        if t==1500:
            assert not w and not s._resting_reviews and not s.resting_pools and not attempted
        else:
            assert w and w.listed_at==h.T and w.identity==(h.Q,'pumpswap',h.U)
            assert w.latest_at==h.T+(60 if t>=60 else 0)
            assert w.warming_only==(warm and t<60)
            quiet=(t==0 and expect_bug)or not attempted
            assert s._resting_reviews==({h.M:w.identity}if quiet else {}),(t,w,s._resting_reviews)
            assert s.resting_pools==(((h.M,*w.identity),)if quiet and t-w.latest_at+h.T<=120 else ()),(t,w,s.resting_pools)
        ticks.append(dict(t=t,attempted=attempted,forwarded=bool(found),watch=bool(w),
                          warming=bool(w and w.warming_only),resting_reviews=bool(s._resting_reviews),
                          resting_pools=bool(s.resting_pools),latest=w.latest_at-h.T if w else None))
    assert calls==[0,30,60,90,120,150,180,1499],calls
    return ticks
def main():
    result={}
    for name,root in [('first',V1),('revised',V2)]:
        h.AFTER=root
        result[name]={'active':sequence(h.load(root),False,name=='first'),
                      'warming':sequence(h.load(root),True,name=='first')}
    for label in ('active','warming'):
        assert result['first'][label][1:]==result['revised'][label][1:]
    first_result=json.loads((HERE/'attempt01.json').read_bytes())
    assert sha((HERE/'attempt01.json').read_bytes())=='625be72d6747c5dad00ad37fb3c3c284efa06bcfb85a49a336f2c2dbadad7ba4'
    env=h.load(V2)
    repeated=audit.run(env)
    assert repeated==first_result['synthetic'] and audit.clocks(env)==first_result['clock']
    prior=json.loads((HERE/'receipt.json').read_bytes())
    assert all(h.sync(probe(V2,life))==expected['revision']for life,expected in prior['mixed'].items())
    result.update(manifest=sha(manifest),increment=sha(diff),python_files=len(pykeys),changed_files=files,
                  changes_sha256={name:sources[name]for name in files},previous_matrix_unchanged=len(repeated),
                  staggered_expiry_batches=len(prior['mixed']),previous_millisecond_and_cache_matrix_unchanged=True,
                  script=sha(Path(__file__).read_bytes()),module_files={p:sha((HERE/p).read_bytes())for p in ('harness.py','audit.py','mixed.py')},
                  status='PASS. Both false initial rest flags observed in seal one, repaired in seal two. Subsequent watch histories match.')
    data=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    path=HERE/'revision2.json'
    if path.exists():assert path.read_bytes()==data
    else:
        with path.open('xb')as f:f.write(data)
    print(result['status'],len(pykeys),sha(data))
if __name__=='__main__':main()
