"""Reachable 31-entry queue built from two prior, individually legal pages."""
import sys,asyncio,json,hashlib,runpy
from pathlib import Path
HERE=Path(__file__).resolve().parent
ctx=runpy.run_path(str(HERE/'saturation.py'))
probe,root,pin,tag,matrix,sha=(ctx[k] for k in 'probe root pin tag matrix sha'.split())
Fixture,load,guard,labels,A,row,BASE,T=(probe[k] for k in 'Fixture load guard labels A row BASE T'.split())
async def test(e):
    cases={}
    for owner in ('jup','ray','overflow','none'):
        for when in ('stale','cross','valid','absent'):
            anchors=[] if when=='absent' else [row(age=604800000-{'stale':1000,'cross':3000,'valid':350000}[when])]
            z=Fixture(e,anchors=anchors)
            seq=[A]+labels(30,'l')
            created={m:T-649+i*.5 for i,m in enumerate(seq)}
            for page,at in ((seq[:20],T-120),(seq[20:],T-60)):
                assert len(page)<=20 and max(at-created[m] for m in page)<600
                assert z.a.launches.due({m:created[m] for m in page},set(),at)==[]
            assert len(z.a.launches.pending)==31
            await z.ctx()
            z.clock.move(2)
            opt={owner:[seq[-1]]} if owner!='none' else {}
            r=await z.scan(profiles=['p'],launch=[],fetched=[A,seq[-1]],after=2 if when=='cross' else 0,**opt)
            r['lengths']=list(map(len,r['groups']))
            r['attempted_queue']=[m for m,(_,at) in z.a.launches.pending.items() if at]
            assert r['duplicate_count']==0 and r['panel_reads']==[0,1,2,3]
            cases[owner+'_'+when]=r
    return cases
async def main():
    sys.addaudithook(guard)
    before=await test(load(BASE))
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    after=await test(load(root))
    added=[k for k,v in after.items() if len(v['groups'])>len(before[k]['groups'])]
    doc={'manifest':pin,'checker':sha(Path(__file__).read_bytes()),'loader':sha((HERE/'saturation.py').read_bytes()),
         'original':before,'candidate':after,'additional_calls':added}
    print('extra',added)
    for name in after:
        if name.startswith('jup_'):
            print(name,before[name]['lengths'],after[name]['lengths'],after[name]['accepted'])
    packed=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Queue.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(packed)
    assert dest.read_bytes()==packed
    print(sha(packed))
if __name__=='__main__':asyncio.run(main())
