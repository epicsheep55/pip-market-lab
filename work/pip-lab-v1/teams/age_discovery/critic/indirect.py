"""Does an expired page still grant an out-of-rank flow ID a first watch by freeing ranks?"""
from pathlib import Path
import sys,json,asyncio,runpy
HERE=Path(__file__).resolve().parent
env=runpy.run_path(str(HERE/'lineage.py'))
probe,root,pin,tag,matrix,sha,inject=(env[k] for k in 'probe root pin tag matrix sha inject'.split())
Fixture,load,guard,labels,A,row,BASE,T,flow=(probe[k] for k in 'Fixture load guard labels A row BASE T flow'.split())
async def main():
    sys.addaudithook(guard)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    e=inject(load(root))
    rows=labels(30,'n')
    trial={}
    for n in range(1,7):
        for spare in (3,4,5,6):
            for when in ('gone','valid','pre','cross'):
                anchors=[row(k,age=604799000 if when!='valid' else 900000) for k in 'abcdef'[:n]] if when!='gone' else []
                trends=[row(m,age=900000) for m in rows]+[dict(flow(k),protocols=[1001,1002]) for k in 'abcdef']
                assert not e.pc._flow_ids(e.pc._index(trends))
                z=Fixture(e,anchors=anchors,trend=trends)
                first=await z.ctx()
                if when=='pre':z.clock.move(2)
                pre=await z.ctx()
                r=await z.scan(profiles=rows[:spare],fetched='abcdef',delay_other='n0',other_seconds=2 if when=='cross' else 0)
                assert r['duplicate_count']==0 and r['panel_reads']==[0,1,2,3]
                extra=lambda ids:[m for m in ids if m not in rows]
                trial[f'{n}_{spare}_{when}']=dict(initial=extra(first.leads),before=extra(pre.leads),
                       final=extra(r['context']),priced=extra(sum(r['groups'],[])),accepted=r['accepted'],
                       watched=r['watched'],sizes=list(map(len,r['groups'])))
    drift=[k for k,v in trial.items() if k.endswith('_pre') and set(v['accepted']).difference(v['before'])]
    doc=dict(checker=sha(Path(__file__).read_bytes()),manifest=pin,accepted_outside_selection=drift,cases=trial)
    blob=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Indirect.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(blob)
    assert dest.read_bytes()==blob
    print(sha(blob),len(drift))
    for k in ('1_4_pre','4_6_pre','4_6_gone','4_6_cross'):print(k,trial[k])
if __name__=='__main__':asyncio.run(main())
