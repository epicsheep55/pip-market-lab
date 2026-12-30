"""PIP-424. Read-only verifier for Python 3.12 -B -I -S."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2]==(3,12)):
    raise SystemExit('Use Python 3.12 -B -I -S test.py')
base=Path(__file__).resolve().parent
for name,expected in json.loads((base/'Seal.json').read_bytes()).items():
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==expected,name

sys.path.insert(0,str(base))
from forward import D,exclusion,record,top,verify_feasible
from report import OWNERS,evaluate


def synthetic():
    def sale(sym,t,u,gain):
        return dict(symbol=sym,decision=t,entry=t,exit=u,debit='0.50',cap='0.62',credit=str(D('.5')+D(gain)))
    a=sale('A','2025-09-01T01:00Z','2025-09-02T01:00Z','.02')
    b=sale('A','2025-11-30T01:00Z','2025-12-01T00:00Z','.01')
    c=sale('A','2025-12-02T01:00Z','2025-12-03T01:00Z','.03')
    d=sale('B','2026-01-01T01:00Z','2026-01-02T01:00Z','.02')
    e=sale('A','2026-05-01T01:00Z','2026-05-02T01:00Z','-.02')
    f=sale('A','2026-10-01T01:00Z','2026-10-02T01:00Z','.01')
    x=exclusion([a,b,c,d,e,f])
    assert x['blocked']=={'B':'A','C':'A','D':''} and x['skip']==[a,b,d,f]
    assert top([a,d])[0]=='A' and top([e])==('',0)
    out=record(x['skip'],'T')
    assert out['end_cash']==D('8.06') and out['net']==D('.04')
    assert out['less_sale']==D('.02') and out['eligible_less']==D('.01')
    assert out['free_open']==D('7.52') and out['opening_debit']==D('.50')
    assert record([c],'B')['less_sale']==0 and record([],'T')['net']==0
    try:
        verify_feasible([dict(a,decision='2025-09-01T00:00Z',debit='.63')])
    except ValueError:
        pass
    else:
        raise AssertionError('Unsupported lot accepted')


synthetic()
for owner in OWNERS:
    args=['--verify'] if owner=='median_day' else []
    job=subprocess.run([sys.executable,'-B','-I','-S','test.py',*args],cwd=base/owner,
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    if job.returncode:
        raise AssertionError((owner,job.stdout.decode(errors='replace')))
for name,raw in evaluate().items():
    assert (base/name).read_bytes()==raw,name
with (base/'Histories.csv').open(newline='') as f:
    h=list(csv.DictReader(f))
assert len(h)==104 and all(r['signs']!='+++' for r in h)
primary=[r for r in h if r['path']=='skip' and r['cohort']=='primary' and D(r['less_sale'])>0]
assert len(primary)==8 and all(r['signs']=='-+-' for r in primary)
print('PIP-424 verified. 52 pairs, 156 frozen leaders, 416 period comparisons, 9 owners, 4 byte-identical files.')

