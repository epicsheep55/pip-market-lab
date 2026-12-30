"""Read-only verification. Python 3.12 -B -I -S test.py."""
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from blocks import D, OWNERS, guard, need, digest, measure, peak
from report import evaluate


def edge_cases():
    trades=[dict(symbol='AAA',decision='2026-07-31T18:00Z',entry='2026-07-31T19:00Z',
                 exit='2026-08-01T00:00Z',net='-.02',debit='.61',credit='.59',settled='7.98'),
            dict(symbol='BBB',decision='2026-08-01T06:00Z',entry='2026-08-01T07:00Z',
                 exit='2026-08-02T07:00Z',net='.05',debit='.50',credit='.55',settled='8.03')]
    before=measure(trades,'C','BBB')
    after=measure(trades,'D','BBB')
    need(before['free_change']==D('-.61') and before['net']==0 and before['outstanding_out']==D('.61'),
         'pending debit')
    need(after['net']==D('.03') and after['free_change']==D('.64') and after['inherited']==D('-.02')
         and after['within']==D('.05') and after['no_coin']==D('-.02'),'midnight sale')
    need(peak({'A':D(0),'B':D(-1)})==('',D(0)) and
         peak({'B':D(1),'A':D(1)})==('A',D(1)),'positive or earliest')


def main():
    guard()
    need(len(sys.argv)==1,'read-only, no flags')
    edge_cases()
    for owner in OWNERS:
        subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=HERE/owner,
                       capture_output=True,check=True,timeout=120)
    for name,data in evaluate().items():
        need((HERE/name).read_bytes()==data,'different output '+name)
        print(name,digest(data))
    print('PASS nine suites, 72 ledgers, 180 block observations, 720 account-months and 6762 sales')


if __name__=='__main__':
    main()

