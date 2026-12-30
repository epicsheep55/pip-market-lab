"""Read-only laboratory replay. Uses only artificial data and source under live33."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
SHARED = ('execution/fixture.py', 'execution/Result.json', 'opportunity/lead/reference_rate.py',
          'routing/select_preview.py', 'routing/proposal/core/pipeline.py', 'validation/recheck.py')
CHECKS = ('overlap/verify.py', 'overlap/guard.py', 'overlap/challenge.py', 'overlap/reference.py',
          'overlap/binding.py', 'overlap/routing.py', 'critic/check.py', 'critic/harness.py',
          'critic/guard_cases.py','critic/routing_check.py')


def shared_hashes():
    return {name:sha256((HERE.parent/name).read_bytes()).hexdigest() for name in SHARED}


def compute():
    hashes = shared_hashes()
    if not __debug__ or hashes['execution/fixture.py'] != (
            'e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10'):
        raise ValueError('Expected the verified 50-cent synthetic example and enabled assertions')
    observed = runpy.run_path(str(HERE/'integration.py'))['result']()
    observed['ballot_columns'] = ['approved','external_stub_calls','complete','failed','deadline']
    observed['ballot'] = runpy.run_path(str(HERE/'wiring.py'))['verify']()
    observed['challenges'] = {name:runpy.run_path(str(HERE/name))['verify']() for name in CHECKS}
    if hashes != shared_hashes():
        raise ValueError('Shared proposal changed during verification')
    observed['shared_sha256'] = hashes
    return json.loads(json.dumps(observed, allow_nan=False))


def verify():
    original = json.loads((HERE/'Result.json').read_bytes())
    if original['shared_sha256'] != shared_hashes():
        raise ValueError('The recorded integration used different source artifacts')
    replay = compute()
    if original != replay:
        raise ValueError('Results changed')
    return dict(integration=len(replay['integrated']), ballot=len(replay['ballot']),
                independent_modules=len(replay['challenges']), matched_timing=len(replay['matched_timing']))


if __name__ == '__main__':
    print(verify())
