"""Synthetic-only independent duration arithmetic and hostile metadata checks."""
from duration_audit import *
from pathlib import Path
from copy import deepcopy


def test():
    example=Path(__file__).resolve().parent.parent/'architecture'/'duration'/'Example.json'
    raw=example.read_bytes()
    verified=audit(raw,SYNTHETIC,'synthetic')
    assert verified['starts']==dict(empty=26,matched=3,incomplete=1,invalid=1)
    assert verified['team_cells']==dict(empty=271,leader=7,invalid=1)
    assert verified['minimum_all']==dict(too_high=7)
    assert verified['minimum_matched']==dict(too_high=4)
    assert verified['missing_by_offset']=={0:0,2:1,11:0}
    p=verified['matched'][20]
    assert list(p['by_start'])==[19,31,49]
    assert p['net_versus_cash']==(F(-619,600),F(95,24),F(1297,1000))
    assert p['long_minus_short']==F(3493,1500)
    assert p['transitions']=={'gain_to_loss':1,'loss_to_gain':3}
    assert p['omitted_start']==31
    assert p['without_best']==p['disjoint_delta']==F(1497,1000)
    assert p['disjoint_supported']==2 and p['disjoint'][43]is None
    assert verified['matched'][0]['long_minus_short']==F(7,3)
    assert verified['matched'][50]['long_minus_short']==F(1393,600)
    x=json.loads(raw)
    count=0
    def mutation(fn):
        nonlocal count
        bad=deepcopy(x)
        fn(bad)
        blob=json.dumps(bad).encode()
        try:audit(blob,sha256(blob).hexdigest(),'synthetic')
        except ValueError:
            count+=1
            return
        raise AssertionError('accepted bad row')
    mutation(lambda a:a['rows'].pop())
    mutation(lambda a:a['rows'].append(a['rows'][0]))
    mutation(lambda a:a.update(kind='recorded'))
    mutation(lambda a:a.update(method='changed'))
    for field,v in dict(index=19,start=20,cutoff=1,team='ai',state='empty',passing=0).items():
        mutation(lambda a:a['rows'][0].update({field:v}))
    for field,v in dict(time='1798340400',base='Z',quote='USDT',ask=3,bid='101',yes=9,min_status='fits').items():
        mutation(lambda a:a['rows'][0]['leader'].update({field:v}))
    for j,offset in enumerate(HORIZONS):
        t=1798340400+1200*offset
        for field,v in dict(index=12,start=13,period='other',quote='USDT',bid='0',time=str(t+1081),state='missing').items():
            mutation(lambda a:a['rows'][0]['observations'][j].update({field:v}))
        mutation(lambda a:a['rows'][0]['observations'][j].update(time=str(t+899)))
        for bound in [t+900,t+1080]:
            sample=deepcopy(x['rows'][0])
            sample['observations'][j]['time']=str(bound)
            assert row(sample).state=='leader'
    return dict(seats=len(x['rows']),rejected_changes=count,accepted_clock_limits=6)


if __name__=='__main__':print(test())
