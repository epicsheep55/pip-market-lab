"""Read-only PIP-470 route check. The synthetic test run itself is recorded separately."""
from pathlib import Path
from hashlib import sha256
import json,runpy,sys

HERE=Path(__file__).resolve().parent
OP=HERE.parent/'operator'
LOCK='14007c22ff4560206477bda632afceb1297cb6bedabc5fce387b22f50c5d3785'

def pin(path):
    return sha256(path.read_bytes()).hexdigest()

def verify():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    path=HERE/'Receipt.json'
    assert pin(path)==LOCK
    receipt=json.loads(path.read_bytes())
    assert pin(OP/'trial02.json')==receipt['trial02']
    assert pin(OP/'offline.py')==receipt['offline_runner']
    assert receipt['exit_code']==0 and receipt['outputs']['tests']==12
    assert all(receipt['outputs'][k]==0 for k in ('skipped','errors','failed','expected_failures','denied'))
    manifest=json.loads((OP/'trial02.json').read_bytes())
    for name,digest in receipt['sources'].items():
        assert digest==manifest[name]==pin(OP/'trial02'/name)
    if (HERE/'trial02').is_dir():
        paths=list((HERE/'trial02').rglob('*.py'))
        assert len(paths)==receipt['scanner_python_sources']==281
        for p in paths:
            assert pin(p)==manifest[p.relative_to(HERE/'trial02').as_posix()]
        assert pin(HERE/'offline.py')==receipt['offline_runner']
    base=runpy.run_path(str(HERE/'reference/check.py'))['verify']()
    critic=runpy.run_path(str(HERE/'critic/check.py'))['verify']()
    assert base['unchanged_files']==12 and critic['arithmetic_cases']==48
    return dict(recorded_passes=12,clock_cases=48,unchanged_files=12,network_attempts_denied=0)

if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
