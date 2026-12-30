"""Cross-check the single portable test module with both independent static audits."""
import json
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / 'operator/trial01'


def check():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -B -I -S')
    audits = {name:runpy.run_path(str(HERE/name/'audit.py'))['check']()
              for name in ('stop_gap','critic')}
    expected = audits['stop_gap']
    cmd = ['uv','run','--offline','--no-config','--no-project','--isolated',
           '--no-python-downloads','--python',sys.executable,'--no-build',
           '--default-index','https://pypi.org/simple','--with-requirements',
           str(STAGE/'requirements.txt'),'python','-B','-I',str(HERE/'offline.py')]
    result = subprocess.run(cmd, cwd=HERE, check=True, capture_output=True, timeout=150)
    observed = json.loads(result.stdout)
    assert audits['critic']['guard_phases']==expected['guard_counts']
    assert audits['critic']['test_sha256']==observed['test_hash']
    assert observed['passed']==expected['methods']==audits['critic']['methods']
    actual = observed['synthetic']
    assert actual['replies']==expected['expected_requests']
    assert actual['reads']==expected['expected_synthetic_reads']
    assert actual['complete']==expected['expected_complete'] and actual['held']==expected['expected_held']
    return dict(unittests=observed, reviews=audits, real_requests=0, authorization=False)


if __name__ == '__main__':
    assert check() == json.loads((HERE/'Result.json').read_bytes())
    print('Verified seven methods, nineteen synthetic reads and twenty-three mock requests.')
