"""Default offline preflight. Explicit result replay only after the operator releases it."""
from pathlib import Path
from hashlib import sha256
import json
import os
import runpy
import sys

HERE=Path(__file__).resolve().parent


def offline(evt,args):
    if evt.startswith(('socket.', 'subprocess.', 'urllib.', 'http.client.', 'os.spawn',
                       'os.exec', 'os.system', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir')):
        raise PermissionError(evt)
    if evt=='open' and args[2] & (os.O_CREAT|os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_APPEND):
        raise PermissionError('writes disabled')


def verify(real=False):
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise RuntimeError('Python 3.12 with assertions required')
    def local(name):
        return runpy.run_path(str(HERE/name))
    q=local('quality.py')
    q['pin_sources']()
    pins=q['decode']((HERE/'Freeze.json').read_bytes())
    assert all(sha256((HERE/k).read_bytes()).hexdigest()==v for k,v in pins['files'].items())
    people=q['decode']((HERE/'Owners.json').read_bytes())
    assert len(people)==3 and {r['id'] for r in people}=={'execution','stop_gap','critic'}
    assert len({r['file'] for r in people})==3 and all(r['file'] in pins['files'] for r in people)
    examples=local('fixtures.py')['check']()
    boundary=local('stop_gap/boundaries.py')['check']()
    integration=local('stop_gap/integration.py')['check']()
    critic=local('critic/check.py')['check']()
    audit=local('critic/integration.py')['check']()
    assert boundary['synthetic_cases']==153 and integration['synthetic_cases']==92
    assert integration['exact_boundary']=='tight' and integration['rounded_equal_but_above']=='wide'
    assert audit['total']==211 and critic['checks']==audit['original_cases']==209
    assert examples['overlap_for_identical_margins']==[14,0]
    assert critic['comparable_at_same_margins']==[0,14]
    report=dict(research_only=True,orders=0,observed_packets=0,expected_symbols=28,
                expected_slots=56,boundary_controls=153,boundary_integration=92,
                denominator_controls=209,denominator_integration=211,
                malformed_envelope_refusals=examples['envelope_refusals'],verified=True)
    if real:
        source=(q['PAPER']/'tape'/'Quotes.json').read_bytes()
        answer=q['evaluate_bytes'](source)
        assert q['decode']((HERE/'Result.json').read_bytes())==answer
        g=answer['groups']
        for metric in ('symbols','expected_slots','paired_present','paired_valid','paired_eligible'):
            assert g['regular'][metric]+g['movers'][metric]==g['all'][metric]
        assert sum(v['attempted'] for v in g['all']['by_feed'].values())==answer['queries']
        assert sum(v['returned'] for v in g['all']['by_feed'].values())==answer['returned']
        report.update(observed_packets=1,queries=answer['queries'],returned=answer['returned'],
                      paired_valid=g['all']['paired_valid'],paired_eligible=g['all']['paired_eligible'])
    return report


if __name__=='__main__':
    sys.dont_write_bytecode=True
    sys.addaudithook(offline)
    assert sys.argv[1:] in ([],['--result'])
    print(json.dumps(verify(bool(sys.argv[1:])),sort_keys=True))
