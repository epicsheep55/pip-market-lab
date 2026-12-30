"""PIP-372. Recheck only, no write mode."""
import subprocess
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from phase import OWNERS, digest, need
from report import evaluate


def main():
    need(len(sys.argv)==1 and sys.flags.isolated and sys.dont_write_bytecode and
         sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12), 'use Python 3.12 -B -I -S')
    for name in OWNERS:
        args = [sys.executable,'-B','-I','-S','test.py']
        if name=='critic':
            args.append('archive')
        subprocess.run(args,cwd=HERE/name,check=True,capture_output=True,timeout=120)
    for name,blob in evaluate().items():
        need((HERE/name).read_bytes()==blob,'changed result '+name)
        print(name,digest(blob))
    print('PASS nine suites, 64 phases, 128 alternating dates, 128 common timestamp comparisons')


if __name__=='__main__':
    main()

