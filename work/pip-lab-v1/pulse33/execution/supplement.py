"""Reconstruct two display supplements after the frozen account test."""
from fractions import Fraction
import json
from pathlib import Path
import runpy
import sys

P=Path(__file__).resolve().parent
R=runpy.run_path(str(P/'verify.py'))
load,read,digest=R['load'],R['read'],R['digest']


def validate():
    end=read('End.json')
    for file,key in [('SpreadFreeze.json','spread_sha256'),('DepthFreeze.json','supplement_sha256')]:
        data=read(file)
        assert digest(file)==end[key] and all(digest(f)==pin for f,pin in data['files'].items())
        if end['second_sha256']:
            assert data['frozen_ns']<read('SecondBook.json')['started_ns']
    observed=read('Spreads.json')
    assert load('spreads.py')['report']()==observed
    assert load('depth.py')['result']()==read('Depth.json')
    independent=load('stop_gap/validate_spreads.py')
    verified=0
    for visit,pin in [('First',independent['FIRST']),('Second',end['second_sha256'])]:
        if not pin or any(x.get('unavailable') for x in observed['observations'][visit]):
            continue
        expected=independent['_book'](P/(visit+'Book.json'),pin,visit)
        for record in observed['observations'][visit]:
            row=expected[record['market']]
            assert record['spread_bps_midpoint']==row['spread_bps']
            for side in ('ask','bid'):
                assert Fraction(row[side+'_capacity_usd'])==Fraction(record['displayed_'+side+'_value_usd'])
            verified+=1
    return dict(checked_spreads=verified,checked_capacities=verified*2,orders=0,research_only=True)


if __name__=='__main__':
    sys.dont_write_bytecode=True
    sys.addaudithook(R['local_only'])
    print(json.dumps(validate(),sort_keys=True))
