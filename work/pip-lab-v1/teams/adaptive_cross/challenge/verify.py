"""Verify the sealed lead inputs, map the picks into all three account targets."""
import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal as D, getcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
getcontext().prec = 70


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    with (HERE.parent/path).open(encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def verify():
    check(sys.version_info[:2]==(3,12),'version')
    receipt = json.loads((HERE.parent/'Run.json').read_text())
    check(receipt['missing_required_marks']==0 and receipt['withheld']==[], 'coverage')
    for name in ('Months.csv','Picks.csv','Targets.csv'):
        check(sha(HERE.parent/name)==receipt['files'][name]['sha256'],name)
    for file in ('Audit.json','Methods.json'):
        for name,digest in json.loads((HERE/file).read_text())['files'].items():
            check(sha(HERE/name)==digest,name)
    assets = ('SPY','QQQ','NVDA','GOOGL','BTC','ETH')
    policies = ('SPY','QQQ','AI','Mix','Trend','Relative')
    targets = {}
    checked = Counter()
    for row in read('Targets.csv'):
        key = row['cost'],row['month'],row['policy']
        check(key not in targets,'duplicate')
        target = {s:D(row[s]) for s in assets}
        check(min(target.values())>=0 and sum(target.values())<=D(1)+D('1e-47'),'weights')
        targets[key] = target
    for row in read('Picks.csv'):
        key = row['cost'],row['month']
        picks = [row['first'],row['second']]
        for s in assets:
            equal = sum(targets[(*key,p)][s] for p in policies)/6
            adaptive = sum((equal if p=='Equal' else D(0) if p=='Cash' else targets[(*key,p)][s]) for p in picks)/2
            matched = equal*(2-picks.count('Cash'))/2
            for name, want in [('Equal',equal),('Adaptive',adaptive),('Matched',matched)]:
                check(abs(want-targets[(*key,name)][s])<D('1e-47'),(key,s,name))
                checked[name] += 1
    check(dict(checked)==dict.fromkeys(['Equal','Adaptive','Matched'],936),'count')
    files = ('../Run.json','verify.py','Review.md','Methods.json','Audit.json','Results.json','Attribution.csv')
    data = dict(input_hashes_checked=['Months.csv','Picks.csv','Targets.csv'],
                lead_unpriced=receipt['missing_required_marks'], lead_withheld=receipt['withheld'],
                target_values_checked=dict(checked),
                hashes={name:sha(HERE/name) for name in files})
    encoded = (json.dumps(data,indent=2)+'\n').encode('ascii')
    dest = HERE/'Verification.json'
    if dest.exists():
        check(dest.read_bytes()==encoded,'changed verification')
    else:
        dest.write_bytes(encoded)
    print('Verified lead files, protocol, outputs and',sum(checked.values()),'target weights')


if __name__=='__main__':
    verify()
