"""Cross-stage omission, substitution and resealing challenges on invented data."""
import runpy
from copy import deepcopy
from pathlib import Path
import unittest
D=Path(__file__).resolve().parent
example=runpy.run_path(str(D/'fiction.py'))['example']
state=runpy.run_path(str(D/'state.py'))
replay=state['replay']
events=state['example_events']

def check_result(result,n):
    if (result['mode']!='fictional' or result['hypothetical']!=n or result['official']!=1 or
        result['official_credit']!=0 or result['verified_trades']!=0 or
        result['live_authority'] is not False or result['trusted'] is not False):
        raise ValueError(result)
    return result

def omission_paths(x):
    if isinstance(x,dict):
        for k,v in x.items():
            yield [k]
            for suffix in omission_paths(v):
                yield [k]+suffix
    if isinstance(x,list):
        for i,row in enumerate(x):
            for suffix in omission_paths(row):
                yield [i]+suffix

def proof():
    case=example()
    dropped={}
    for cap,name in enumerate(state['STAGES'],start=1):
        count=0
        for path in [[name]]+[[name]+p for p in omission_paths(case[name])]:
            changed=deepcopy(case)
            cursor=changed
            for key in path[:-1]:
                cursor=cursor[key]
            del cursor[path[-1]]
            check_result(replay(changed,events(changed)),cap)
            count+=1
        dropped[name]=count
    return dict(omitted_synthetic_fields_and_containers=dropped,
                prefix=[check_result(replay(case,events(case)[:i]),1+i)['hypothetical'] for i in range(4)])

class StateTests(unittest.TestCase):
    def test_all_omissions(self):
        self.assertEqual(proof()['prefix'],[1,2,3,4])

    def test_scope_cannot_upgrade(self):
        for mode in ['verified','actual','reviewed','summary','retained','approved',True,None]:
            case=dict(example(),mode=mode)
            check_result(replay(case,events(case)),1)
        case=dict(example(),trusted=True)
        check_result(replay(case,events(case)),1)

    def test_pricing_can_be_seen_before_market_without_credit(self):
        case=example()
        self.assertTrue(state['_valid'](case,1))
        case['market']['rows'][1]['macro_yes']=False
        self.assertTrue(state['_valid'](case,1))
        check_result(replay(case,events(case)),1)
        case=example()
        case.pop('costs')
        check_result(replay(case,events(case)),3)

    def test_later_match_after_stale_selection_cannot_rescue_it(self):
        case=example()
        rows=case['market']['rows']
        rows[0].update(macro_yes=True,veto=False,market=909,migration=909)
        for i in [0,1]:
            case['market']['selected']=i
            check_result(replay(case,events(case)),1)

    def test_full_fiction_is_never_evidence(self):
        case=example()
        seq=events(case)
        check_result(replay(case,seq),4)
        self.assertEqual(replay(case,seq+seq)['reason'],'extra_event_refused')
        check_result(replay(case,seq+seq),4)

if __name__=='__main__':
    unittest.main()
