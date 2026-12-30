"""Verify frozen public study files independently. Python 3.12 -B -I -S."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
FILES=('custody.py','controls.py','verify.py','Owners.json','Review.md',
       'critic/verify.py','critic/Review.md','reference/verify.py','reference/Review.md')

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('use isolated Python 3.12 -I -S with assertions')
    hashes={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [(o['id'],o['file']) for o in owners]==[
        ('challenge','custody.py'),('reference','reference/verify.py'),('critic','critic/verify.py')]
    records={o['id']:runpy.run_path(str(HERE/o['file']))['verify']() for o in owners}
    challenge,ranking,requests=records.values()
    claim=challenge['claim']
    assert claim['control']==len(ranking['baseline'])==requests['distinct_chosen']==12
    assert ranking['overlay']==ranking['baseline'] and ranking['slots']==requests['original_slots']==36
    assert claim['tokens']==ranking['coins']==requests['ordinals']['coin']==requests['ordinals']['pool']==45
    assert ranking['complete']==requests['complete_screens']==0
    assert ranking['partial']==requests['screens']['partial']==12
    assert ranking['rows']==requests['shortlist_inputs']==526
    assert ranking['reads']==requests['calls'] and sum(ranking['reads'].values())==requests['http_200']==65
    assert ranking['gap_ns']==requests['monotonic_gaps_ns']==[challenge['clocks']['ns'][key]
                                                              for key in ('minimum_gap','maximum_gap')]
    assert challenge['clocks']['us']['first_to_last']+challenge['clocks']['first_delay_us']==requests['elapsed_us']
    assert len(set(ranking['active_coins'])-set(ranking['baseline']))==claim['active_names_outside_final_control']==1
    assert claim['outsider_screens']==[s['position'] for s in ranking['screens'] if s['tier38']>=1]
    assert ranking['upper']==claim['relaxed_upper_bound']==0
    assert ranking['lost']==ranking['replacements']==ranking['earlier']==requests['changed_slots']==0
    assert ranking['additional']==claim['new_choices']==ranking['edges']==0
    assert requests['terminal_chain_matches'] and not requests['per_request_uniqueness_independently_proven']
    controls=runpy.run_path(str(HERE/'controls.py'))['verify']()
    assert len(set(controls['negative_controls']))==12 and controls['baseline_accepted']
    assert hashes=={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    return dict(artifacts=hashes,audits=records,controls=controls)

def verify():
    payload=(json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert payload==(HERE/'Receipt.json').read_bytes()
    return dict(receipt=sha256(payload).hexdigest(),recorded_reads=65,partial=12,
                original_tokens=12,alternative_tokens=12,additional=0,upper=0,negative_checks=12)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
