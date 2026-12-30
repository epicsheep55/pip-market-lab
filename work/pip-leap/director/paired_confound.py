"""Two synthetic identification failures under the neutral 60-slot comparison."""
from pathlib import Path
from decimal import Decimal as D
from fractions import Fraction as F
import sys,json
HERE=Path(__file__).resolve().parent
DESK=HERE.parent/'signals'/'observer'
sys.path.insert(0,str(DESK))
import observer,fixture
assert Path(observer.__file__).resolve()==DESK/'observer.py'
assert Path(fixture.__file__).resolve()==DESK/'fixture.py'
def book(r,mid,half):
    r['ask']=str(D(mid)+D(half))
    r['bid']=str(D(mid)-D(half))
    r['minimum']='5'

def experiment(spread=False):
    x=fixture.fixture()
    for i,frame in enumerate(x['entries']):
        for g in frame['teams'].values():
            g['rows']=[g['rows'][k] for k in (0,4)]
            for j,r in enumerate(g['rows']):
                book(r,100,'0.04' if j==1 and spread else '0.01')
    plans=observer.freeze(x['entries'])
    assert len(plans.plans)==540
    for i,frame in enumerate(x['exits']):
        for g in frame['teams'].values():
            g['rows']=[g['rows'][k] for k in (0,4)]
            for j,r in enumerate(g['rows']):
                change=0 if spread or j==1 else (1 if i%4<2 else -1)
                book(r,100+change,'0.04' if j==1 and spread else '0.01')
    def evaluate():
        rows=observer.evaluate(plans,x['exits'])
        primary,bases,n=observer.grid(rows,'primary')
        starting_bid=observer.grid(rows,'primary_bid')[0]
        assert all(r['entry_floor'] is False for r in rows)
        assert all(r['control'] and r['focal'] for r in rows)
        assert all(r['values']['rank']==0 for r in rows if r['values']['leader'] is not None)
        return dict(qualified=len(rows),priced=n,priced_starts=sum(y is not None for y in primary),
                    distinct_focal_bases=len(bases),cleared_entry_minimum=0,
                    leader_positive_after_charge=sum(r['values']['leader']>0 for r in rows if r['values']['leader'] is not None),
                    leader_average_pct=float(observer.avg(observer.grid(rows,'leader')[0])),
                    primary_difference_pp=float(observer.avg(primary)),
                    bid_to_bid_difference_pp=float(observer.avg(starting_bid)),
                    distinct_nonempty_slot_means=sorted({float(y) for y in primary if y is not None}))
    d=evaluate()
    assert d['priced']==540
    if spread:
        exact=100*F(998,1000)*(F(9999,10001)-F(9996,10004))
        assert d['primary_difference_pp']==float(exact) and d['bid_to_bid_difference_pp']==0
        assert d['leader_positive_after_charge']==0
        return d
    assert d['primary_difference_pp']==0 and d['bid_to_bid_difference_pp']==0
    # The complete outcome and this adverse missingness fixture have exactly
    # the same frozen choices. No replacement occurs after deleting a mark.
    for i,frame in enumerate(x['exits']):
        if i%4>=2:
            for g in frame['teams'].values():g['rows']=g['rows'][:1]
    missed=evaluate()
    assert (missed['priced'],missed['priced_starts'],missed['distinct_focal_bases'])==(270,30,18)
    assert missed['primary_difference_pp']==float(F(9980,10001))
    assert len(missed['distinct_nonempty_slot_means'])==1
    return dict(complete=d,selective_missing_nines=missed)

if __name__=='__main__':
    result=dict(static_prices_unequal_spreads=experiment(True),symmetric_mark_changes=experiment(),
                scope='Synthetic controls only. Not estimates of actual market effects or missingness.')
    print(result)
    (HERE/'paired-confound.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
