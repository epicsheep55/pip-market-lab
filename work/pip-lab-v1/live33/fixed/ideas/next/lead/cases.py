"""Declared two-mark controls on an explicitly assumed paper lot."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
DRIVER=run_path(str(HERE/'replay.py'))
sample=DRIVER['synthetic']
replay=DRIVER['replay']
COST=DRIVER['COST']


def protective():
    case=sample()
    previous=case['checks'][1]['sale']
    # Independent new $0.89 quote after the $0.90 first mark. No use of entry reverse.
    q=454912
    later=dict(previous,at=3712,spot='0.89',quoted=q,minimum=COST['MODEL']['minimum'](q,75))
    case['checks'][0].update(spot='0.90',sale=later)
    return case


def explore():
    cases={'ordinary':sample(),'stop':protective()}
    def add(name,source='ordinary'):
        case=deepcopy(cases[source])
        cases[name]=case
        return case
    add('stop_sale_missing','stop')['checks'][0]['sale']=None
    add('stop_sale_stale','stop')['checks'][0]['sale']['at']=3651
    add('missing_first_mark')['checks'][0]=None
    add('profit_tier')['checks'][0].update(spot='1.30')
    # Complete, price-consistent sale, but the stop no longer holds at recheck.
    q=511138
    add('rebound','stop')['checks'][0]['sale'].update(spot='1',quoted=q,
                                                       minimum=COST['MODEL']['minimum'](q,75))
    add('wrong_lot')['purchase']['units']-=1
    add('before_review')['purchase']['at']=105
    add('false_acceptance')['review']['approved']=True
    add('refused_review')['review']['assume_checked']=False
    add('later_absent','stop')['checks'].pop()
    add('late_mark')['checks'][0]['at']+=1
    add('unprompted_sale')['checks'][0]['sale']=deepcopy(cases['stop']['checks'][0]['sale'])
    outcomes={}
    for name,record in cases.items():
        unmodified=deepcopy(record)
        r=replay(record)
        assert record==unmodified and r['authorized_purchases']==r['authorized_sales']==r['credit']==0
        outcomes[name]=r['hypothetical']
    assert outcomes['stop']==outcomes['later_absent']
    assert outcomes['ordinary']['settled_at']==7312 and outcomes['stop']['settled_at']==3712
    assert outcomes['ordinary']['reason']=='TWO_HOUR_COMPARISON'
    assert outcomes['stop']['reason']=='HARD_STOP'
    for name in ('wrong_lot','before_review','refused_review','false_acceptance'):
        o=outcomes[name]
        assert o['state']=='held' and o['ledger'] is None and not o['units']
    for name in ('missing_first_mark','stop_sale_missing','stop_sale_stale',
                 'rebound','profit_tier','late_mark','unprompted_sale'):
        o=outcomes[name]
        assert o['state']=='open' and o['units']==511138 and o['comparison'] is None
        assert o['ledger']['paid_network']==50000 and o['ledger']['locked']==754475
    assert outcomes['profit_tier']['required_units']==255569
    assert outcomes['rebound']['reason']=='barrier_changed'
    active=cases['stop']
    basis=F(COST['evaluate'](active['review'])['ceiling']['entry_micro_usd'])
    assert F(9,10)*511138<=basis*F(85,100)<511138
    assert F(13,10)*511138>=basis*F(120,100)
    for name in ('ordinary','stop'):
        h=outcomes[name]
        assert h['state']=='closed' and h['units']==0 and h['ledger']['paid_network']==100000
        assert h['ledger']['locked']==754475
        balance=h['ledger']['remaining_usdc']+h['ledger']['remaining_native']*F(60,1000)
        assert balance==F(h['comparison']['free_end'])
    return dict(illustrative_only=True,eligible_purchases=0,eligible_sales=0,
                ordinary_input=sample(),stop_input=protective(),outcomes=outcomes)
