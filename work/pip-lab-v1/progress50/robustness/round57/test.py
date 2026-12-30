"""PIP-418 sealed replay. Python 3.12 -B -I -S test.py, no writes."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2]==(3,12)):
    raise SystemExit('Use Python 3.12 -B -I -S test.py')
base=Path(__file__).resolve().parent
for name,expected in json.loads((base/'Seal.json').read_bytes()).items():
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==expected,name
sys.path.insert(0,str(base))
from ledger import D,blocks,leader,read
from report import evaluate,OWNERS


def fixtures():
    def sale(symbol,entry,exit_day,gain):
        return dict(symbol=symbol,entry=entry,exit=exit_day,decision=entry,
                    debit='0.60',credit=str(D('.60')+D(gain)),gross=gain)
    e=sale('C','2025-11-30T23:00Z','2025-12-01T00:00Z','-.04')
    x=sale('A','2026-04-03T01:00Z','2026-04-04T01:00Z','.02')
    y=sale('B','2026-06-02T01:00Z','2026-06-03T01:00Z','.02')
    block=dict(blocks([e,x,y]))
    assert block['A']['free_change']==D('-.60') and block['A']['sales']==0
    assert block['B']['net']==D('-.04') and block['B']['free_change']==D('.56')
    assert block['B']['residual']==block['B']['net'] and not block['B']['coin']
    assert block['C']['coin']=='A' and block['C']['residual']==D('.02')
    assert block['D']['residual_close']==D('7.98') and block['D']['free_close']==D('8')
    assert leader([y,x])[0]=='A' and leader([])==('',D(0),{})


fixtures()
for owner in OWNERS:
    for args in ([[],['--audit']] if owner=='omit_jump' else [[]]):
        job=subprocess.run([sys.executable,'-B','-I','-S','test.py',*args],cwd=base/owner,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
        if job.returncode:
            raise AssertionError((owner,job.stdout.decode(errors='replace')))
for name,raw in evaluate().items():
    assert (base/name).read_bytes()==raw,name
histories=list(read(base/'Histories.csv'))
data=list(read(base/'Blocks.csv'))
assert len(histories)==52 and len(data)==208
for cohort,count in [('primary',40),('followup',12)]:
    h=[r for r in histories if r['cohort']==cohort]
    assert len(h)==count
    assert all(D(r['residual_close'])<8 and '++++' not in
               (r['raw_signs'],r['residual_signs'],r['gross_residual_signs']) for r in h)
    assert sum(D(r['residual_gross'])>0 for r in h)==2
assert sum(int(r['sales']) for r in data)==7678
assert sum(int(r['reviews']) for r in data)==101296
assert sum(int(r['carry_out']) for r in data)==sum(int(r['carry_in']) for r in data)==54
print('PIP-418 verified. All 9 owner checks, 52 histories, 208 blocks, 7,678 settled sales and 3 matching outputs.')

