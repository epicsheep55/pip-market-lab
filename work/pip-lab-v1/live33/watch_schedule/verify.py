"""Offline reconciliation of the three independent trial02 replays."""
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent


def verify():
    assert sys.version_info[:2] == (3,12) and __debug__
    script = lambda path: runpy.run_path(str(HERE / path))
    lead = script('replay.py')
    assert lead['serialized']() == (HERE/'Counts.json').read_text(encoding='utf-8')
    evidence = json.loads((HERE/'Counts.json').read_text(encoding='utf-8'))
    for name,cases in evidence['modes'].items():
        active = int(name!='market_only')
        assert cases['changed_by_rank'] == [48*active,0,0,0]
        assert cases['lead']['inspections'][1] == [0,1,2]
        assert cases['lead']['affected_added'] == active
        assert cases['warning']['order_only'] == int(name=='market_carry')
    independent = script('months/check.py')
    independent['verify']()
    cases = independent['build']()
    for mode in ('funded','reference'):
        r = cases[mode]
        assert set(r['clear'][-1]) == {1,2,3} and set(r['repeat'][-1]) == {2,3,4}
        assert r['three_repeats'][-1] == [4]
    critic = script('critic/check.py')['check']()
    assert critic['selected_warning_swap'] == critic['selected_no_penalty'] == 3
    assert critic['selected_three_penalties'] == 1 and critic['retained_after_expiry'] == 2
    compare = lead['paired']
    assert compare([1,2,3],[0,1,2],{0}) == dict(changed_penalty=1,before_only=1,after_only=1,affected_added=1,order_only=0)
    assert compare([1,2,3],[3,1,2],{0}) == dict(changed_penalty=1,before_only=0,after_only=0,affected_added=0,order_only=1)
    assert compare([3],[0,1,2],{0,1,2}) == dict(changed_penalty=3,before_only=1,after_only=3,affected_added=3,order_only=0)
    assert compare([],[],set()) == dict(changed_penalty=0,before_only=0,after_only=0,affected_added=0,order_only=0)
    assert compare(None,[],set()) is None and compare([],None,set()) is None
    print('Trial02 handoffs verified across 768 paired cases, 22 independent cases and adverse controls.')


if __name__ == '__main__':
    verify()
