"""Counterfactual A removed at initial selection while a second unrelated hint still qualifies."""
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
    originals=labels(30,'n')
    traces={}
    for rank in range(1,8):
        ordered=list('bcdefg')
        ordered.insert(rank-1,A)
        trends=[row(k,age=900000) for k in originals]+[dict(flow(k),protocols=[1001,1002]) for k in ordered]
        assert not e.pc._flow_ids(e.pc._index(trends))
        for when in ('same','x_later','x_earlier','x_valid'):
            arms={}
            for name,direct in (('none',''),('without_a','xbcd'),('without_both','bcd'),('both','axbcd')):
                rem={'a':1000,'x':{'same':1000,'x_later':1500,'x_earlier':500,'x_valid':8000}[when]}
                entries=[row(k,age=604800000-rem.get(k,150000)) for k in direct]
                z=Fixture(e,anchors=entries,trend=trends)
                initial=await z.ctx()
                r=await z.scan(profiles=originals[:6],fetched=[A],delay_other='n0',other_seconds=2)
                assert r['duplicate_count']==0 and r['panel_reads']==[0,1,2,3]
                arms[name]=dict(initial=[m for m in initial.leads if m not in originals],
                    final=[m for m in r['context'] if m not in originals],
                    priced=[m for m in sum(r['groups'],[]) if m not in originals],accepted=r['accepted'],watch=r['watched'])
            traces[when+'_'+str(rank)]=arms
    drift=[k for k,r in traces.items() if A in r['both']['accepted'] and A not in r['without_a']['priced']]
    doc=dict(checker=sha(Path(__file__).read_bytes()),manifest=pin,only_a_removed_delta=drift,cases=traces)
    blob=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Simultaneous.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(blob)
    assert dest.read_bytes()==blob
    print(sha(blob),drift,traces['same_6'])
if __name__=='__main__':asyncio.run(main())
