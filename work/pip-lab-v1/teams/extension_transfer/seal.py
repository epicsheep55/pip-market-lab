"""Lock the design, inherited source files and preflight before opening price inputs."""
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / 'hold_extension'
BASE = {
    '../hold_extension/Protocol.md': '8594bcdec1a1d81c14a986eee84cb7df714287f902225e67ff0012a35efdb3d3',
    '../hold_extension/score.py': '66088f9391817a5b04ddb1bf1a35b7ea8a66c0e77cedc60bfa959d020e680868',
    '../hold_extension/freeze.py': '3d1d0beb3bd0001f55541a76798aa6fb3d235be53f25f54d300d3866c9f3b16c',
    '../../engine/rules.py': '6d8314d1b7bcbfb34fd4658a5fca42102b1a0c07b72c6f2263bf27db5183622e',
}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp():
    return datetime.now(UTC).isoformat()


def digest(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def record(path, content, create=False):
    if create and not path.exists():
        with path.open('x', encoding='ascii', newline='\n') as f:
            json.dump(dict(utc=stamp(), sealed=content), f, indent=2, sort_keys=True)
            f.write('\n')
    check(json.loads(path.read_bytes())['sealed'] == content, 'changed ' + path.name)
    return digest(path)


def baseline():
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, 'use Python 3.12 -B')
    for name, sha in BASE.items():
        check(digest(HERE/name) == sha, 'inherited file changed ' + name)
    return BASE


def locked(stage=None):
    plan = record(HERE/'plan.json', dict(prior=baseline(), design=digest(HERE/'Protocol.md'),
                  seal=digest(HERE/'seal.py')), stage == 'design')
    if stage == 'design':
        return plan
    tests = json.loads((HERE/'synthetic.json').read_bytes())['sealed']
    code = {p: digest(HERE/p) for p in ['transfer.py', 'preflight.py']}
    check(tests['passed'] >= 20 and tests['source'] == code, 'preflight out of date')
    return record(HERE/'code.json', dict(plan=plan, code=code, preflight=digest(HERE/'synthetic.json')),
                  stage == 'code')


if __name__ == '__main__':
    check(sys.argv[1:] in ([], ['design'], ['code']), 'seal.py [design|code]')
    print(locked(sys.argv[1] if len(sys.argv) > 1 else None))
