"""Multi-cycle cadence and expiry probe for mixed cases. Synthetic only."""
from pathlib import Path
import sys,asyncio,json,runpy
HERE=Path(__file__).resolve().parent
ctx=runpy.run_path(str(HERE/'saturation.py'))
probe,root,pin,tag,matrix,sha=(ctx[k] for k in 'probe root pin tag matrix sha'.split())
Fixture,load,guard,labels,A,row,BASE,T=(probe[k] for k in 'Fixture load guard labels A row BASE T'.split())
assert sha((HERE/'saturation.py').read_bytes())=='3147a758243e786596ef4a388c99cbc9e0d780d6a58deca2b7a2fd3813e76ad4'

async def run(e):
    timeline={}
    for right in (1,31):
        for size in (0,28,29,30,31):
            for quote_type in ('same','missing','changed','echo'):
                z=Fixture(e,anchors=[row(age=(604800-right)*1000)])
                first=await z.scan(profiles=[A])
                assert first['watched']==[A]
                for m in labels(size,'w'):
                    z.a._watched[m]=e.f._WatchedPool(('pair-'+m,'pumpswap','USDC'),T,T,T)
                traces={}
                for elapsed in (30,35,59,60,65,90):
                    z.clock.move(T+elapsed-z.clock.now)
                    opts={}
                    if elapsed==30:
                        if quote_type=='changed':opts['rowchanges']={'pair':'other'}
                        if quote_type=='echo':opts['rowchanges']={'observed_at':T}
                    ids=labels(size,'w')+([] if elapsed==30 and quote_type=='missing' else [A])
                    snap=await z.scan(profiles=['p'],fetched=ids,after=2 if elapsed==30 else 0,**opts)
                    assert snap['duplicate_count']==0
                    assert snap['panel_reads']==[0,1,2,3]
                    a=z.a._watched.get(A)
                    traces[elapsed]=dict(size=list(map(len,snap['groups'])),lookup=A in sum(snap['groups'],[]),
                        quoted=A in snap['accepted'],resting=A in snap['resting'],
                        listed=(a.listed_at-T) if a else None,latest=(a.latest_at-T) if a else None,
                        checked=(a.checked_at-T) if a else None,poll=(z.a._watch_poll-T if z.a._watch_poll is not None else None),
                        watch_count=len(z.a._watched))
                timeline[f'{right}_{size}_{quote_type}']=traces
    # Age and clock reversals are evaluated on the same page, including after the ordinary refresh.
    for side in ('wall','mono','both'):
        z=Fixture(e)
        trace=[]
        for wall,tick in ((0,0),(1,1),(2,2),(.5 if side!='mono' else 2.1,.5 if side!='wall' else 3),
                          (.75,182),(180,183),(359,359),(360,360)):
            z.clock.now=T+wall
            z.clock.tick=100+tick
            trace.append([wall,tick,list((await z.ctx()).leads)])
        timeline['clock_'+side]=trace
    return timeline

async def main():
    sys.addaudithook(guard)
    orig=await run(load(BASE))
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    trial=await run(load(root))
    unexpected=[]
    # Compare at the first test frame, when prior state and inputs are identical.
    # Later frames may diverge due to watch pacing but never renew via a recheck.
    for key,t in trial.items():
        if key.startswith('clock_'):continue
        if len(t[30]['size'])>len(orig[key][30]['size']):unexpected.append(key+'_new_call')
        if any(x['listed'] not in (0,None) for x in t.values()):unexpected.append(key+'_renew')
        if any(x['lookup'] and x['resting'] for x in t.values()):unexpected.append(key+'_rest')
    doc=dict(manifest=pin,checker=sha(Path(__file__).read_bytes()),before=orig,after=trial,unexpected=unexpected)
    raw=(json.dumps(doc,sort_keys=True,separators=(',',':'))+'\n').encode()
    dest=HERE/(tag+'Cycles.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(raw)
    assert dest.read_bytes()==raw
    print(sha(raw),len(trial),unexpected)
    for k in ('1_0_same','31_0_same','31_30_same','31_0_changed','31_0_missing'):
        print(k,trial[k][30],trial[k][35])
if __name__=='__main__':asyncio.run(main())
