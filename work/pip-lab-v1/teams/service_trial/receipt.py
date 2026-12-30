"""Append-only local receipts for PIP-305, Python 3.12, stdlib."""
from pathlib import Path
import hashlib
from datetime import datetime, timezone
import sys
import json

BASE = Path(__file__).resolve().parent
RECEIPTS = BASE / 'receipts'
STAGES = [
    ('plan', 'service_trial', ['Plan.md', 'receipt.py']),
    ('handoff', 'setter to service_trial', ['setter', 'buyer']),
    ('solution', 'solver to service_trial', ['solver']),
    ('grade', 'service_trial', ['grade.py', 'results']),
    ('review', 'setter to service_trial', ['setter/review']),
    ('report', 'service_trial', ['README.md', 'Practice.html', 'practice.py', 'verify.py'])
]

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def collect(paths,stage):
    result = {}
    for name in paths:
        p = BASE / name
        if not p.exists():
            raise ValueError(f'Missing {name}')
        for f in sorted(p.rglob('*')) if p.is_dir() else [p]:
            if not f.is_file():
                continue
            rel = f.relative_to(BASE).as_posix()
            if stage == 'handoff' and rel.startswith('setter/review/'):
                continue
            result[rel] = sha(f)
    return result

def record(action):
    prev = None
    prior_time = None
    for n,(label,role,paths) in enumerate(STAGES, 1):
        p = RECEIPTS / f'{n:02}-{label}.json'
        if action=='check' and not p.exists():
            raise ValueError(f'Missing {label} receipt')
        files = collect(paths, label)
        if not files:
            raise ValueError('Empty receipt')
        if label == 'handoff':
            buyer = {k[6:]:v for k,v in files.items() if k.startswith('buyer/')}
            source = {k[17:]:v for k,v in files.items() if k.startswith('setter/questions/')}
            if not buyer or buyer != source or not any(k.startswith('setter/key/') for k in files) or not any(k.startswith('setter/retest/') for k in files):
                raise ValueError('Missing or inconsistent buyer inputs, key or retest')
        data = dict(stage=label,role=role,previous_receipt_sha256=prev,sha256=files)
        if action==label:
            data['received_utc']=datetime.now(timezone.utc).isoformat(timespec='microseconds')
            RECEIPTS.mkdir(exist_ok=True)
            with p.open('x',encoding='utf-8',newline='\n') as out:
                json.dump(data,out,indent=2)
                out.write('\n')
            print(p.name, data['received_utc'], len(files), sha(p))
            return
        current=json.loads(p.read_text(encoding='utf-8'))
        stamp = datetime.fromisoformat(current.pop('received_utc'))
        if current != data or (prior_time is not None and stamp <= prior_time):
            raise ValueError(f'Changed {label} files, metadata or UTC order')
        prior_time=stamp
        prev=sha(p)
    if action!='check':
        raise ValueError(action)
    print('All six stage receipts match in order.')

if __name__=='__main__':
    if sys.version_info[:2]!=(3,12):
        raise SystemExit('Use Python 3.12.')
    record(sys.argv[1])
