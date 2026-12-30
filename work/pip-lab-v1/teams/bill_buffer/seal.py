"""Lock study inputs and code once. Never update a previous receipt."""
import datetime
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STUDY = ROOT.parent / 'monthly_test'
RECEIPTS = ['Freeze.json', 'Calculation.json', 'TimingLock.json']

def require(q, msg):
    if not q:
        raise ValueError(msg)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def checked(folder, name):
    receipt = json.loads((folder / name).read_text(encoding='utf8'))
    for path, sha in receipt['files'].items():
        require(digest(folder / path) == sha, 'changed sealed file ' + path)
    return receipt['files']

def original():
    paths = set(RECEIPTS + ['TimingResult.json', 'TimingLedger.csv', 'Reconcile.csv'])
    for lock in RECEIPTS:
        paths.update(checked(STUDY, lock))
    return ['Plan.md', 'seal.py'] + ['../monthly_test/' + p for p in sorted(paths)]

def save_new(name, data):
    path = ROOT / name
    if path.exists():
        require(data == path.read_bytes(), 'replay differs from ' + name)
    else:
        with path.open('xb') as out:
            out.write(data)

def json_bytes(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + '\n').encode()

def seal(name, paths):
    require(not (ROOT / name).exists(), 'already sealed ' + name)
    files = {p:digest(ROOT/p) for p in paths}
    save_new(name, json_bytes({'utc':datetime.datetime.now(datetime.UTC).isoformat(), 'files':files}))
    print(name, len(files), 'files', digest(ROOT / name))

def verify():
    checked(ROOT, 'Code.json')
    checked(ROOT, 'Inputs.json')
    original()

require(sys.version_info[:2] == (3, 12) and __debug__, 'use Python 3.12 -B')
if __name__ == '__main__':
    if sys.argv[1:] == ['freeze']:
        seal('Inputs.json', original())
    elif sys.argv[1:] == ['code']:
        checked(ROOT, 'Inputs.json')
        original()
        seal('Code.json', ['Inputs.json', 'replay.py'])
    elif sys.argv[1:] == ['results']:
        verify()
        seal('Receipt.json', ['Code.json', 'Results.json', 'Months.csv', 'Reductions.csv', 'Cases.csv'])
    else:
        verify()
        checked(ROOT, 'Receipt.json')
        print('All sealed files match.')
