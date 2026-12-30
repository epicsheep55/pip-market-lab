"""PIP-378. Read-only reconstruction and comparison with archived files."""
import subprocess
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from report import evaluate
from settlement import D, OWNERS, guard, need, digest, strongest, attribution


def test_months():
    rows = [
        dict(entry='2026-08-31T23:00Z',exit='2026-09-01T00:00Z',settled='8.4',gross='.41'),
        dict(entry='2026-09-10T00:00Z',exit='2026-09-11T00:00Z',settled='8.1',gross='-.29'),
        dict(entry='2026-10-31T20:00Z',exit='2026-11-01T20:00Z',settled='8.2',gross='.11')]
    out = attribution('restart',rows)
    need([r['n'] for r in out.values()]==[0,2,0,1],'exit calendar')
    need(strongest({k:x['net'] for k,x in out.items()})==('2026-09',D('.1')),'tie')
    need(strongest({'2026-01':D(-1),'2026-02':D(0)})==('',D(0)),'no positive month')


def main():
    guard()
    need(len(sys.argv)==1,'read-only test takes no arguments')
    test_months()
    for name in OWNERS:
        subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=HERE/name,
                       check=True,capture_output=True,timeout=120)
    for name,blob in evaluate().items():
        need(blob==(HERE/name).read_bytes(),'reproduction failed '+name)
        print(name,digest(blob))
    print('PASS 9 suites, 64 accounts, 640 account-months, 560 paired omissions, 5900 sales')


if __name__=='__main__':
    main()

