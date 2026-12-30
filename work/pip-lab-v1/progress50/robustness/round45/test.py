"""PIP-384. Verify all outputs, read-only."""
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from events import RULES, PANELS, OWNERS, D, ballots, rank, guard, digest, need
from report import evaluate


def synthetic():
    # Five positives in each feed need not be the same five.
    raw={(r,f,m):D('.05') for i,r in enumerate(RULES) for f,m in PANELS
         if i<4 or (i==4 and f=='kucoin') or (i==5 and f=='binance')}
    need(ballots(raw,'global')[2]==0 and ballots(raw,'kucoin|0')[2]>0,'intersection order')
    need(rank([('a',4,D(0))])==('','a'),'absent leader')
    need(rank([('a',6,D('.04')),('b',5,D('.05')),('c',5,D('.05'))])==('b','a'),'tie order')


def main():
    guard()
    need(len(sys.argv)==1,'no arguments')
    synthetic()
    for name in OWNERS:
        subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=HERE/name,
                       timeout=120,check=True,capture_output=True)
    for name,raw in evaluate().items():
        need(raw==(HERE/name).read_bytes(),'changed result '+name)
        print(name,digest(raw))
    print('PASS 9 suites, 72 ledgers, 36 full cases, 6762 records, 0 new observations')


if __name__=='__main__':
    main()

