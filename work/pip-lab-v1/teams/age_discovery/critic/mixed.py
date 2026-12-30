"""Adversarial order and expiry sweep. Classify only clear authority failures as violations."""
from pathlib import Path
from itertools import product
from collections import Counter
import sys,json,asyncio,runpy
HERE=Path(__file__).resolve().parent
env=runpy.run_path(str(HERE/'lineage.py'))
probe,root,pin,tag,matrix,sha,inject=(env[k] for k in 'probe root pin tag matrix sha inject'.split())
Fixture,load,guard,labels,A,row,BASE,T,flow=(probe[k] for k in 'Fixture load guard labels A row BASE T flow'.split())
async def main():
    sys.addaudithook(guard)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    e=inject(load(root))
    basic=labels(30,'n')
    stats=Counter()
    examples={}
    orderings=('abcdef','fedcba','xadbyc','afbced','bdaecf','axybzc')
    ordinary_rank='abcdefg'
    for source,stale_mask,mode in product(orderings,range(64),('overlap','quiet','locked')):
        expired={m for i,m in enumerate(source) if stale_mask&(1<<i)}
        anchors=[row(m,age=604799000 if m in expired else 900000) for m in source]
        trend=[row(m,age=900000) for m in basic]+[dict(flow(m),protocols=[1001,1002]) for m in ordinary_rank]
        assert not e.pc._flow_ids(e.pc._index(trend))
        z=Fixture(e,anchors=anchors,trend=trend)
        first=await z.ctx()
        if mode=='quiet':
            idle={m:e.f.Candidate(mint=m,price=1.1,symbol='S',observed_at=T,buys_5m=6,sells_5m=4,volume_5m=500)
                  for m in basic[-6:]}
            z.a._quiet_leads=e.f._update_quiet({},first,idle,T)
        profiles=basic[:6] if mode=='overlap' else []
        z.clock.move(2)
        live=await z.ctx()
        existing=set(profiles)|e.f.SKIP
        def selected(c):return e.f._context_ids(c,existing,z.a._quiet_leads,z.clock.now)
        planned=selected(live.anchor_view(budget=True))
        independent=selected(live.anchor_view(ordinary=True))
        actual=selected(live)
        result=await z.scan(profiles=profiles,fetched=list(ordinary_rank+'xyz')+basic[-6:])
        assert result['duplicate_count']==0 and result['panel_reads']==[0,1,2,3]
        ordered=sum(result['groups'],[])
        prior=len(profiles)+len(planned)
        assert len(ordered)<=prior and len(result['groups'])<=(prior+29)//30
        allowed=set(profiles+independent+actual)
        unauthorized=set(ordered)-allowed
        missing=set(actual)-set(ordered)
        rejected=missing.intersection(set(independent)|set(live._anchor_slots))
        # Also identify lost opportunities but allow withholding independent roles which never fit budget.
        stale_used=unauthorized&expired
        stats['frames']+=1
        for label,group in (('outside_all',unauthorized),('expired_outside_all',stale_used),
                            ('different_from_live',missing),('not_recovered',rejected)):
            if group:
                stats[label]+=1
                key=mode+'_'+label
                examples.setdefault(key,dict(order=source,expired=sorted(expired),planned=planned,current=actual,
                    ordinary=independent,observed=ordered,affected=sorted(group)))
    report=dict(manifest=pin,checker=sha(Path(__file__).read_bytes()),summary=stats,examples=examples)
    raw=(json.dumps(report,sort_keys=True,indent=1)+'\n').encode()
    dest=HERE/(tag+'Mixed.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(raw)
    assert dest.read_bytes()==raw
    print(sha(raw),stats)
    for k,v in examples.items():print(k,v['order'],v['expired'],v['affected'])
if __name__=='__main__':asyncio.run(main())
