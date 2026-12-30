"""Read-only PIP-411 verification. Run in Python 3.12 with -B -I -S."""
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
from ledger import D,run,select,datetime,read
from report import OWNERS,evaluate


def synthetic():
    for date in ('2026-10-31','2026-11-01','2026-11-02'):
        day=datetime.fromisoformat(date+'T18:00Z')
        assert select('odd',day)==(2 if day.day%2 else 1)
        assert select('even',day)+select('odd',day)==3
    k=('full','kucoin','0')
    def review(t,s='X'):
        return dict(decision='2026-11-'+t+':00Z',symbol=s)
    a,b,c=review('01T00'),review('01T06'),review('01T12')
    idx=('kucoin','0',a['decision'],'X',2)
    lot=dict(decision=a['decision'],symbol='X',cap='.62',debit='.60',credit='.55',exit=b['decision'])
    probes={idx:('bought',lot)}
    trial=run(k,'odd',[a,b,c],probes)
    assert [r['status'] for r in trial['reviews']]==['bought','busy']
    assert trial['halt']==c['decision'] and trial['cash'] is None
    probes['kucoin','0',c['decision'],'X',1]=('close',None)
    check=run(k,'odd',[a,b,c,review('30T18'),review('30T18','')],probes)
    assert [r['status'] for r in check['reviews']]==['bought','busy','close','late','blank']
    assert D(check['cash'])==D('7.95')
    probes['kucoin','0',c['decision'],'X',1]=('open',None)
    assert run(k,'odd',[c],probes)['halt']==c['decision']


synthetic()
for owner in OWNERS:
    arguments=[[]] if owner!='median_day' else [['--verify']]
    if owner=='omit_jump':
        arguments.append(['--audit'])
    for args in arguments:
        job=subprocess.run([sys.executable,'-B','-I','-S','test.py',*args],cwd=base/owner,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
        if job.returncode:
            raise AssertionError((owner,job.stdout.decode(errors='replace')))
for filename,data in evaluate().items():
    assert (base/filename).read_bytes()==data,filename
checks=json.loads((base/'Checks.json').read_bytes())
assert not checks['halted'] and not checks['overlaps']
assert len(read(base/'Histories.csv'))==32 and len(read(base/'Divergence.csv'))==8
print('PIP-411 verified. 16 controls, 16 mixed schedules, nine checks, 38,976 reviews, 2,712 repeated sale records and five tables.')

