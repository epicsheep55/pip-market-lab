"""Longitudinal fairness with synthetic timestamps only. Never starts a job or obtains data."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import *
def designed():
    items=[(f'src{group}',f'p{i:03d}',f'id{group}_{i:03d}',f'g{group}',2*VOL-i)for group in range(6) for i in range(100)]
    catalog={(v,p):(a,g,'USD',P,True)for v,p,a,g,t in items}
    providers={v:(2,0,False)for v,p,a,g,t in items}
    return items,catalog,providers
def fixture(spec,t,prior):
    items,market,limits=spec
    now=T+60*t
    rows=tuple((v,p,now,10_000,10_001,P,P,vol)for v,p,a,g,vol in items)
    return Case(str(t),rows,market,limits,now=now,capacity=12,last=prior.copy(),turn=t)
def alternate(c,reverse):
    # Diagnostic only. The synthetic fixtures have one eligible source per asset.
    # No budget, timing or quote change can be bypassed by the exploration slot.
    rows=c.rows[::-1] if reverse else c.rows
    by={}
    for row in rows:
        venue,pair,ts,b,a,buy,sell,volume=row
        asset,group,currency,minimum,yes=c.catalog[(venue,pair)]
        assert yes and currency=='USD'and ts==c.now and 0<minimum<=c.ticket<=min(buy,sell)
        assert volume>=VOL and b<a and 999*a<=1001*b
        assert c.providers[venue]==(2,0,False)
        if asset not in c.last or c.now-c.last[asset]>=300:
            by.setdefault(group,[]).append((-volume,asset))
    items=set()
    for group,eligible in by.items():
        eligible.sort()
        items.add(eligible[0][1])
        remaining=[a for _,a in eligible[1:]]
        if group=='g'+str(c.turn%6):
            items.add(next((a for a in remaining if a not in c.last),remaining[0]))
        else:
            items.add(remaining[0])
    return items
def verify_policy(mode):
    spec=designed()
    history={}
    counts=Counter()
    trace=[]
    for t in range(60):
        c=fixture(spec,t,{}if mode=='forgotten' else history)
        if mode=='unseen':
            picks=alternate(c,False)
            assert picks==alternate(c,True)
            # Independently reconstruct the expected two IDs from positions in the group.
            manual=set()
            for group in range(6):
                ready=[f'id{group}_{i:03d}'for i in range(100)if history.get(f'id{group}_{i:03d}',0)<=c.now-300]
                manual.add(ready.pop(0))
                if group==t%6:
                    unvisited=[x for x in ready if x not in history]
                    if unvisited:ready=unvisited
                manual.add(ready[0])
            assert picks==manual
        else:
            primary_result=call(c,'given')
            assert primary_result==call(c,'reverse')==choose(c)
            strict(c,primary_result)
            picks={r['asset']for r in primary_result['shortlist']}
        assert len(picks)==c.capacity and Counter(a[2]for a in picks)=={str(g):2 for g in range(6)}
        assert mode=='forgotten' or all(history.get(a,0)<=c.now-300 for a in picks)
        n=len(picks-set(history))
        counts.update(picks)
        history.update({a:c.now for a in picks})
        trace.append(dict(pass_index=t,first=n,distinct=len(history),picks=sorted(picks)))
    assert len(counts)=={'present':60,'forgotten':12,'unseen':115}[mode]
    return dict(distinct=len(history),occurrences=counts.total(),unseen=600-len(history),
                repeat=counts.total()-len(history),max_per_asset=max(counts.values()),
                group_review_slots={str(i):sum(cnt for a,cnt in counts.items()if a[2]==str(i))for i in range(6)},
                trace=trace)
def report(tag):
    assert tag.isalnum()
    src=pins('Rotation.md','rotation.py','audit.py','Preflight.json','../screen.py')
    assert src['Rotation.md']=='ff4787a922e6e7cc119d0e5b9201c3a7491a0ce63061a4a9092b24cfde04cb27'
    sealed()
    rec={mode:verify_policy(mode)for mode in ('present','forgotten','unseen')}
    assert src==pins(*src)
    result=dict(sources=src,assets=600,groups=6,passing=60,per_snapshot=12,coverage_minutes_bound_for_10080=10080//12,records=rec)
    print('Rotation',save(here/f'Rotation-{tag}.json',result))
    for mode,row in rec.items():print(mode,{k:v for k,v in row.items() if k!='trace'})
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    report(sys.argv[1])
