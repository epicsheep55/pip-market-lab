"""Read-only PIP-404 check. Python 3.12 -B -I -S test.py."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2] == (3,12)):
    raise SystemExit('Use Python 3.12 -B -I -S test.py')
base=Path(__file__).resolve().parent
for name,expected in json.loads((base/'Seal.json').read_bytes()).items():
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==expected,name
sys.path.insert(0,str(base))
from ledger import D,drop
from report import OWNERS,evaluate,joint


def synthetic():
    def lot(t,v):
        return dict(entry=t,credit=str(20+v),debit='20')
    rows=[lot('2026-01-02T11:00Z',5),lot('2026-01-01T10:00Z',5),lot('2026-01-01T22:00Z',-5)]
    cutoff=drop(rows,'sale')
    assert cutoff['tie_n']==2 and cutoff['tie_used']==1 and cutoff['items']==[rows[1]['entry']]
    assert cutoff['after']==0 and drop(rows,'date')['items']==['2026-01-02']
    assert drop(rows[-1:],'sale')['k']==0
    tie=joint({'a':{'x':3,'y':3,'z':-4},'b':{'x':4,'y':2,'z':-4}},True)
    assert tie['ties']==['x','y'] and tie['dates']==['x']
    assert joint({'a':{'x':5},'b':{'y':2}},False)['upper']==2
    try:
        joint({'a':{'x':5},'b':{'y':2}},True)
    except ValueError:
        pass
    else:
        raise AssertionError('No eligible common dates')


synthetic()
for owner in OWNERS:
    runs=[{'critic':['archive'],'median_day':['--verify']}.get(owner,[])]
    if owner in ('horizons','omit_jump'):
        runs.append(['--archive' if owner=='horizons' else '--audit'])
    for args in runs:
        child=subprocess.run([sys.executable,'-B','-I','-S','test.py',*args],cwd=base/owner,
                             stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
        if child.returncode:
            raise AssertionError((owner,child.stdout.decode(errors='replace')))
for name,raw in evaluate().items():
    assert (base/name).read_bytes()==raw,name
with (base/'Drivers.csv').open(newline='') as f:
    restart=[r for r in csv.DictReader(f) if r['window']=='restart']
assert len(restart)==8
for day,count in [('2026-08-19',3),('2026-08-20',4)]:
    subset=[r for r in restart if r['entry'][:10]==day]
    assert len(subset)==4 and sum(D(r['cash_without'])<=8 for r in subset)==count
print('PIP-404 verified. Nine owner checks, eight histories, twelve joint bounds, four byte-identical outputs.')

