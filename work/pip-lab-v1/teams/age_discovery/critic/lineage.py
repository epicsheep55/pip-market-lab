"""Compare regular discovery with and without the anchor page, including reserve promotions."""
from pathlib import Path
import sys,asyncio,json,runpy,ast
HERE=Path(__file__).resolve().parent
ctx=runpy.run_path(str(HERE/'saturation.py'))
probe,root,pin,tag,matrix,sha=(ctx[k] for k in 'probe root pin tag matrix sha'.split())
Fixture,load,guard,labels,A,row,BASE,T,flow=(probe[k] for k in 'Fixture load guard labels A row BASE T flow'.split())
assert sha((HERE/'saturation.py').read_bytes())=='3147a758243e786596ef4a388c99cbc9e0d780d6a58deca2b7a2fd3813e76ad4'
def inject(e):
    imported={x.asname:x.name for n in ast.parse((root/'data/feeds.py').read_bytes()).body
        if isinstance(n,ast.ImportFrom) and n.module=='data.discovery'
        for x in n.names if x.asname and x.asname.startswith('LAUNCH_')}
    assert imported=={'LAUNCH_MIN_AGE':'MIN_AGE','LAUNCH_MAX_AGE':'MAX_AGE','LAUNCH_CAP':'PER_SCAN'}
    for alias,actual in imported.items():setattr(e.f,alias,getattr(e.q,actual))
    return e
async def matrix_run(e):
    trace={}
    ordinary=labels(30,'n')
    inactive=[row(k,age=900000) for k in ordinary]
    for n in (0,1,2,3):
        support=[row(k,age=900000) for k in 'bcd'[:n]]
        for position in (1,2,3,4,5,6,7):
            ranking=list('bcdefg')
            ranking.insert(position-1,A)
            trends=inactive+[dict(flow(k),protocols=[1001,1002]) for k in ranking]
            assert not e.pc._flow_ids(e.pc._index(trends))
            # Profiles occupy six of the thirty standard leads. Up to six panel extras may fit.
            for outcome in ('strong','weak'):
                variants={}
                for arm in ('valid','none','only_a_removed','pre','cross'):
                    starts=[] if arm=='none' else list(support)
                    if arm not in ('none','only_a_removed'):
                        starts.insert(0,row(age=900000 if arm=='valid' else 604799000))
                    z=Fixture(e,anchors=starts,trend=trends)
                    initial=await z.ctx()
                    z.clock.move(2 if arm=='pre' else 0)
                    res=await z.scan(profiles=ordinary[:6],fetched=[A],after=2 if arm=='cross' else 0,
                        rowchanges={'pair':'other'} if outcome=='weak' else {})
                    assert res['duplicate_count']==0 and res['panel_reads']==[0,1,2,3]
                    variants[arm]=dict(initial=A in initial.leads,final=A in res['context'],accepted=A in res['accepted'],
                        priced=A in sum(res['groups'],[]),watched=A in res['watched'],extra=[m for m in sum(res['groups'],[]) if m not in ordinary],
                        size=list(map(len,res['groups'])))
                trace[f'support_{n}_rank_{position}_{outcome}']=variants
    return trace

async def promotion(e):
    traces={}
    for expired in ('a','b','c','ab','ac','bc','abc','abcd','abcdef'):
        for kind in ('none','profile','queue','watch','jup','held','ray'):
            anchors=[row(k,age=604799000 if k in expired else 900000) for k in 'abcdefghi']
            z=Fixture(e,anchors=anchors)
            await z.ctx()
            opts={}
            if kind=='watch':z.a._watched['d']=e.f._WatchedPool(('pair-d','pumpswap','USDC'),T-36,T-36,T-36)
            elif kind!='none':
                arg={'profile':'profiles','queue':'launch'}.get(kind,kind)
                opts[arg]=['d']
            z.clock.move(2)
            trial=await z.scan(**opts,fetched=list('abcdefghi'))
            assert trial['duplicate_count']==0 and trial['panel_reads']==[0,1,2,3]
            traces[expired+'_'+kind]=trial
    return traces

async def main():
    sys.addaudithook(guard)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    e=inject(load(root))
    trials=await matrix_run(e)
    upgrades=await promotion(e)
    key='support_3_rank_4_strong'
    prints={}
    for arm in ('pre','cross'):
        prints[arm]=[k for k,v in trials.items() if v[arm]['accepted'] and not v['none']['priced']]
    print({k:len(v) for k,v in prints.items()},trials[key])
    print([(k,v['groups']) for k,v in upgrades.items() if k.endswith('_none')])
    doc=dict(manifest=pin,checker=sha(Path(__file__).read_bytes()),without_page_deltas=prints,trial=trials,upgrades=upgrades)
    raw=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Lineage.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(raw)
    assert dest.read_bytes()==raw
    print(sha(raw))
if __name__=='__main__':asyncio.run(main())
