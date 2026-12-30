"""Check only anonymous counts, proof pins and incompatible-history examples."""
from copy import deepcopy
from fractions import Fraction as F
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent


def script(relative):
    return runpy.run_path(str(HERE/relative))


def check_boundaries(ops):
    first = ops['read']('screens/17738.json')[0]
    cycle = first['cycle']
    row = ops['row']
    observed = row(cycle,first)
    empty = dict.fromkeys(observed,0)
    # Blank slots never shrink the ordinal interval or become zero-candidate scans.
    test = ops['summary']([observed, None, empty] + [None]*9)
    assert test['gaps'] == [2,*range(4,13)] and test['cycles_observed']==2
    assert test['observed_row_bounds']['checked']['possible_share_percent'] is None
    assert test['observed_row_bounds']['candidates']['possible_newly_selected']==[0,3]
    missing = deepcopy(first)
    missing['counts'].update(reports=None, omissions=None)
    assert ops['summary']([row(cycle,missing)])['observed_row_bounds']['reports'] is None
    for change in ({'cycle':cycle+1},{'skipped':2},{'failed':True}):
        try:
            row(cycle,first|change)
        except AssertionError:
            continue
        raise ValueError('inconsistent cycle accepted')
    assert script('overlap.py')['check']()==10


def verify():
    assert __debug__ and sys.version_info[:2] == (3,12)
    ops = script('limits.py')
    check_boundaries(ops)
    assert ops['serialized']() == (HERE/'InitialBounds.json').read_text(encoding='utf-8')
    init = ops['build']()
    early = script('months/verify.py')['verify']()
    crit = script('critic/check.py')['verify']()
    assert init['historical']['repeat_intersection'] == crit['historical_repeat_overlap']
    assert crit['retained_first']['rows'] == init['period']['observed_row_bounds']['candidates']['possible_newly_selected']
    assert early['memory']['checks'] is None and early['bounds']['cap3_positive_12_profiles'] == 91
    owners = json.loads((HERE/'Owners.json').read_text(encoding='utf-8'))
    assert {o['id'] for o in owners} == {'opportunity','months','critic'} and len(owners)==3
    assert all((HERE/o['file']).is_file() and o['task'] for o in owners)
    final = ops['build'](final=True)
    result = json.loads((HERE/'Bounds.json').read_text(encoding='utf-8'))
    info = script('route_bounds.py')['build']()
    assert result==dict(selection=final['period'],detail=info)
    assert final['period']['cycles_observed']==12 and final['first_counted_once']
    assert not final['period']['gaps'] and len(set(final['screen_sha256']))==12
    assert script('critic/boundary.py')['verify']()['exhaustive_patterns']==64
    independent = script('critic/packet/check.py')['verify']()
    rates = script('months/packet/verify.py')['verify']()
    assert independent['reviews']['distinct']==[3,31]
    assert independent['failed_checks']['distinct']==[2,9]
    assert independent['hypothetical_pairs']==info['hypothetical_more_pairs_fixed_checks']==[0,9]
    assert independent['failed_cycles']==info['cycles_with_checks']==rates['scope']['affected_cycles']==7
    assert rates['scope']['failure_label_margin_overlap']==[2,9]
    assert rates['scope']['checked_report_overlap']==[9,9]
    assert rates['reports']['equal']==F(35,36) and rates['checks']['equal']==F(1,4)
    assert info['unchanged_observed_labels']==independent['label_totals']
    assert info['two_example_mixture']['implied_check_and_pair_rate']=='15/31'
    for link in re.findall(r'\]\(([^)]+)\)', (HERE/'Review.md').read_text(encoding='utf-8')):
        assert (HERE/link).is_file(),link
    print('PIP-466 sealed counts checked. Twelve cycles, 31 reviews, nine failures. Attribution unidentified.')


if __name__ == '__main__':
    verify()
