"""Simulate real quiet observations rather than constructing a tester-only quiet mark."""
from pathlib import Path
import sys,asyncio,json,runpy
HERE=Path(__file__).resolve().parent
env=runpy.run_path(str(HERE/'lineage.py'))
probe,root,pin,tag,matrix,sha,inject=(env[k] for k in 'probe root pin tag matrix sha inject'.split())
Fixture,load,guard,labels,A,row,BASE,T,flow=(probe[k] for k in 'Fixture load guard labels A row BASE T flow'.split())
async def main():
    sys.addaudithook(guard)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    e=inject(load(root))
    trace={}
    for mode in ('none','one','four'):
        for number in (3,4,5,6):
            rows=labels(30,'n')
            actual=[row(k,age=604799000) for k in {'none':'','one':'a','four':'abcd'}[mode]]
            trends=[row(m,age=900000) for m in rows]+[dict(flow(k),protocols=[1001,1002]) for k in 'abcdef']
            z=Fixture(e,anchors=actual,trend=trends)
            x=await z.ctx()
            assert x.baseline==tuple(rows) and not x.flow_ids
            idle={m:e.f.Candidate(mint=m,price=1.1,symbol='S',observed_at=T,
                buys_5m=6,sells_5m=4,volume_5m=500) for m in rows[-number:]}
            z.a._quiet_leads=e.f._update_quiet({},x,idle,T)
            assert set(z.a._quiet_leads)==set(idle)
            z.clock.move(2)
            current=await z.ctx()
            should=e.f._context_ids(current,e.f.SKIP,z.a._quiet_leads,z.clock.now)
            r=await z.scan(fetched=rows[-number:]+list('abcdef'))
            assert r['duplicate_count']==0 and r['panel_reads']==[0,1,2,3] and len(r['groups'])==1
            got=r['groups'][0]
            trace[mode+str(number)]=dict(expected=should,actual=got,omitted=sorted(set(should)-set(got)),
                added=sorted(set(got)-set(should)),accepted=r['accepted'],watched=r['watched'])
    doc={'manifest':pin,'checker':sha(Path(__file__).read_bytes()),'frames':trace}
    raw=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Quiet.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(raw)
    assert dest.read_bytes()==raw
    print(sha(raw),sum(bool(t['added']) for t in trace.values()))
    for name in ('none4','one4','four6'):
        print(name,{k:v for k,v in trace[name].items() if k not in ('expected','actual')})
if __name__=='__main__':asyncio.run(main())
