"""Compare the initial staged telemetry with the deadline-only revision."""
import asyncio
from pathlib import Path
from budget.peer_drop import check as timing
from budget.critic import check as independent
from critic.staged.check import exercise
import stage_check

HERE=Path(__file__).resolve().parent
ORIGINAL=HERE.parent/'next/data/feeds.py'
REVISION=HERE/'data/feeds.py'


def run():
    old=independent.run(ORIGINAL)
    new=independent.run(REVISION)
    assert len(old['cases'])==len(new['cases'])==15
    assert old['masked_connect']==['outer','exact','late']
    assert not new['masked_connect'] and not new['changed_status']
    changed=[k for k in old['cases'] if old['cases'][k]!=new['cases'][k]]
    assert set(changed)=={'outer','exact','late','late_403','late_418','late_429','late_503'}
    for k in changed:
        a,b=old['cases'][k],new['cases'][k]
        assert a['audits']==b['audits']==0 and a['calls']==b['calls']==4
        if k in old['masked_connect']:
            assert (a['timeouts'],b['timeouts'],b['final'])==(2,3,'ConnectTimeout')
        else:
            assert b['final']=='HTTP '+k.split('_')[1] and b['timeouts']==2
    extras=asyncio.run(independent.exercise(REVISION,verify_revision=True))
    before=timing.run(ORIGINAL)
    after=timing.run(REVISION)
    assert before==after and len(after['header_checks'])==12
    assert after['zero_room']['attempts']==2 and after['zero_room']['reports']==0
    for mode in ('ordinary_after_zero_room','ordinary_after_recovery'):
        assert len(after[mode])==2 and all(v['detail'] is None and v['reports']==2 for v in after[mode])
    old_edge,new_edge=timing.boundary(ORIGINAL),timing.boundary(REVISION)
    assert old_edge['detail']=='1 connection timeout' and new_edge['detail']=='2 connection timeouts'
    assert old_edge['reports']==new_edge['reports']==0
    checked=asyncio.run(exercise(REVISION))
    assert checked['priority_orders']==108 and checked['overlapping']==2
    previous=stage_check.STAGE
    try:
        stage_check.STAGE=HERE
        suite=stage_check.run()
        assert suite['cases']==7
    finally:
        stage_check.STAGE=previous
    return dict(initial=old,revised=new,changed=sorted(changed),additional_denials=extras,
                initial_edge=old_edge,revised_edge=new_edge,caller_budget=after,
                priority=checked,deployment_suite=suite)
