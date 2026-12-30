"""Independent native-size checks with no application import or transport."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
FILES=('verify.py','Owners.json','Review.md','bands.py','projection.py',
       'reference/verify.py','reference/Review.md','critic/verify.py','critic/Review.md')

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('use Python 3.12 -I -S with assertions')
    artifacts={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [(o['id'],o['file']) for o in owners]==[('challenge','bands.py'),
        ('reference','reference/verify.py'),('critic','critic/verify.py')]
    checks={o['id']:runpy.run_path(str(HERE/o['file']))['verify']() for o in owners}
    assert owners[0]['followup']=='projection.py'
    projection=runpy.run_path(str(HERE/'projection.py'))['verify']()
    bands,ref,critic=checks.values()
    assert bands['network']==projection['network']==critic['external_requests']==0
    assert critic['native_entry_observations']==ref['native_observations']==critic['native_sale_observations']==0
    assert not critic['authority'] and not critic['provider_minimum_established']
    assert sum(ref['assigned_labels'].values())==critic['refused_fixed_entries']==5
    assert {str(r['native']):r['cases'] for r in critic['target_comparison']}==ref['assigned_labels']
    assert critic['local_minimum_micro_usdc']==500000 and 'amount_400000' in projection['denied']
    assert [x for x in ref['targets'] if x>=critic['local_minimum_micro_usdc']]==ref['control_amount_gate']
    assert ref['estimate_by_slip_bps']['0']['min_micro']>max(ref['targets'])
    assert len(projection['denied'])==12 and projection['observed_with_flags']==[[True,True],[False,False],[True,False]]
    for row in bands['cases']:
        table={x['rate']:x for x in ref['reference_thresholds'] if
               x['ticket']==row['amount'] and x['gas_each']==row['fee_per_leg']}
        assert row['needs_restore']==table['1']['break_even']>row['upper_zero_bps']
        assert row['needs_95']==table['1']['min_95']
        assert row['needed_low_rate']==table['0.995']['min_95']
        assert row['needed_high_rate']==table['1.005']['min_95']
    for item in bands['arithmetic_only']:
        need=next(r['needs_95'] for r in bands['cases'] if r['amount']==item['amount'] and r['fee_per_leg']==20000)
        assert [s['sale_minimum'] for s in item['sale']]==[need-1,need]
    assert artifacts=={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    return dict(artifacts=artifacts,checks=checks,projection=projection)

def verify():
    result=(json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert result==(HERE/'Receipt.json').read_bytes()
    return dict(receipt=sha256(result).hexdigest(),prior_native_observations=0,arithmetic_boundaries=4,
                local_rejections=12,external_requests=0,authority=False)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
