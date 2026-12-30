"""PIP-466 static reconciliation. Python 3.12 -B -I -S, no live app import."""
from pathlib import Path
import json
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent


def read(relative):
    return (HERE / relative).read_text(encoding='utf-8')


def script(relative):
    return runpy.run_path(str(HERE / relative))


def verify_original():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise RuntimeError('Use Python 3.12 and assertions.')
    owners = json.loads(read('Owners.json'))
    assert len(owners) == len({o['file'] for o in owners}) == 3
    assert {o['id'] for o in owners} == {'opportunity','months','critic'}
    for o in owners:
        f = (HERE / o['file']).resolve()
        assert f.is_relative_to(HERE) and f.stat().st_size > 120 and o['task'].strip()
    report = json.loads(read('Funnel.json'))
    assert report == script('examples.py')['build']()
    assert len(report['synthetic']) == 16
    assert report['archive']['sha256'] == '1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb'
    assert report['archive']['exact50']['reasons'] == dict(
        safety=61,no_sale=7,impact=17,wrong_pool=2,bridge=1)
    assert report['archive']['candidates_with_entry_attempt'] is None
    # The specialist executes only selected source definitions on synthetic snapshots.
    for index in (2,3,4,5,6,7):
        ref = f'months/round{index}/'
        assert script(ref+'check.py')['serialized']() == read(ref+'Counts.json')
    assert script('months/round7/observed.py')['serialized']() == read('months/round7/Observed.json')
    result = script('shortlist.py')['check']()
    assert result == {
        'source_ast_sha256':'7032e40eba6ed683a0a59fa5f5d7a622d2512ef13c333d44ddfa3b9eb698fa3a',
        'timestamp_control':[[3,1,3,0],[4,0,3,1]],
        'weak_singleton_shortlisted':1,'distinct_last_slots':3,
        'shortlisted_by_limit':{'0':0,'1':1,'3':3,'6':6,'9':6},
        'warming_selected_odd_even':[True,False]}
    preflight = script('critic/round2/check.py')['check']()
    assert preflight['synthetic'] == 18 and preflight['reader_calls'] == 4
    assert preflight['first_outcome']['indicative_route_unavailable'] == 2
    assert preflight['http_requests'] == 0
    faults = script('critic/round3/check.py')['check']()
    assert faults == {'original_reproductions':3,'invalid_rejected':48,'states_checked':39,
                      'release_scenarios':16}
    assert script('critic/round4/check.py')['check']() == {
        'rotations':13,'one_displacement':4,'orders':5,'dropped_by_order':0}
    assert script('critic/round5/check.py')['check']() == {
        'synthetic_cases':12,'shortlisted':3,'warning_replacements':1,
        'identical_counts_different_members': True, 'first_difference':'rotate_warned_lead',
        'fresh_sales':0}
    assert script('selection.py')['check']() == 826
    changed = script('critic/round6/check.py')['check']()
    assert changed['lead_warning']['final'] == dict(total=3, recovered=0, lost=1, returned=0)
    assert changed['peer_warning']['final'] == dict(total=3, recovered=1, lost=0, returned=0)
    script('next/verify.py')['verify']()
    for doc in ('Review.md','Handoffs.md'):
        for link in re.findall(r'\]\(([^)]+)\)',read(doc)):
            assert (HERE / link).is_file(),link
    print('PIP-466 OK | 16 batches | 18 route gates | 48 invalid inputs rejected | recovery checked | no new sales')


def verify():
    frozen_sources = script('after_install/sources.py')['frozen_sources']
    with frozen_sources() as seen:
        verify_original()
        assert (True,'core/pipeline.py') in seen and (False,'core/pipeline.py') in seen


if __name__ == '__main__':
    verify()
