"""Rehearse the isolated recovery checks on Windows Python 3.12 -B -I -S."""
from pathlib import Path
from hashlib import sha256
import json,runpy,sys,tempfile
HERE=Path(__file__).resolve().parent

def call(file):
    return runpy.run_path(str(HERE/file))['verify']()

def test_sharing():
    api=runpy.run_path(str(HERE/'probe.py'))
    blocked=[]
    with tempfile.TemporaryDirectory(dir=HERE/'cases') as temp:
        p=Path(temp).resolve()
        assert p.parent==HERE/'cases'
        src=p/'source.dat'
        src.write_bytes(b'synthetic')
        t=api['capture'](p)
        for key,action,expected in [('source.dat','displace','pending'),('source.pending','recover','ready')]:
            with api['held'](p/key,t):
                try:
                    with (p/key).open('r+b'):raise AssertionError('source not held')
                except PermissionError:blocked.append(key)
            assert api[action](p)==expected
        assert src.read_bytes()==b'synthetic'
    return len(blocked)

def verify():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    ref=call('reference/verify.py')
    faults=call('critic/verify.py')
    exits=call('interrupt.py')
    assert ref['helper_sha256']==faults['probe']==sha256((HERE/'probe.py').read_bytes()).hexdigest()
    assert ref['matched']==14 and ref['holds']==12 and len(ref['capture_refusals'])==2
    assert len(faults['restart_states'])==8 and len(faults['edits_preserved'])==6 and not faults['moved_foreign']
    assert len(faults['collisions_held'])==faults['capture_scenarios']==6
    assert len(faults['native_collision'])==2
    assert all(v['move_error'] in (80,183) for v in faults['native_collision'].values())
    assert test_sharing()==2
    assert exits['abrupt_exits']==6 and exits['after_interrupt_holds']==4 and exits['recovered']
    assert len(json.loads((HERE/'Owners.json').read_bytes()))==3
    return dict(independent_states=14,conflict_states=12,adversarial_tests=28,
                identity_preserved=True,abrupt_exits=6,installer_calls=0,applied=False)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
