"""Seal methodology and archives before scoring, then lock source separately."""
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
R1 = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'


def stamp():
    return datetime.now(UTC).isoformat()


def digest(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def material():
    require(digest(LAB/'protocol.json') == R1, 'Round 1 protocol')
    old = json.loads((LAB/'protocol.json').read_text())['data']
    refs = {'protocol.json': R1, 'Study.md': old['spec']}
    refs.update({'engine/'+name: val for name, val in old['rules'].items()})
    for group, hashes in old['sources'].items():
        refs.update({f'inputs/{group}.{suffix}': val for suffix, val in hashes.items()})
    prior = json.loads((LAB/'run01/receipt.json').read_text())
    require(prior['plan'] == R1, 'Round 1 ledger plan')
    refs.update({f"run01/arm-{r['worker']:02d}.json": r['sha'] for r in prior['records']
                 if r['worker'] in {1, 10}})
    require(len(refs) == 16, 'source count')
    for item, value in refs.items():
        require(digest(LAB/item) == value, f'changed: {item}')
    refs['run01/receipt.json'] = digest(LAB/'run01/receipt.json')
    return {'inputs_relative_to_lab': refs, 'design': digest(HERE/'Protocol.md'),
            'seal_code': digest(HERE/'freeze.py')}


def verify(name, content, create=False):
    dest = HERE/name
    if create and not dest.exists():
        with dest.open('x', encoding='ascii', newline='\n') as fp:
            json.dump({'utc': stamp(), 'sealed': content}, fp, indent=2, sort_keys=True)
            fp.write('\n')
    require(json.loads(dest.read_text())['sealed'] == content, f'seal mismatch: {name}')
    return digest(dest)


def sealed(stage=None):
    plan = verify('plan.json', material(), stage == 'plan')
    if stage == 'plan':
        return plan
    return verify('code.json', {'plan': plan, 'score': digest(HERE/'score.py')}, stage == 'code')


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    print(sealed(sys.argv[1] if len(sys.argv) > 1 else None))
