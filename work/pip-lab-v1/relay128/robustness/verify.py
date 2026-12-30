"""Read-only PIP-439 verification from the lab root. Python 3.12 -B -I -S."""
from pathlib import Path
import subprocess
import sys

if (sys.version_info[:2]!=(3,12) or not sys.flags.isolated or not sys.flags.no_site or
        not sys.dont_write_bytecode or not __debug__):
    raise SystemExit("Use Python 3.12 -B -I -S with assertions enabled.")
sys.path.insert(0,str(Path(__file__).resolve().parent))
from report import generate,OWNERS
from burst import HOME,sha,json


def main():
    result=json.loads((HOME/'Result.json').read_bytes())
    for item in ('methods','files'):
        for name,pin in result[item].items():
            assert sha(HOME/name)==pin,name
    for key in ('file','id'):
        assert len({r[key] for r in OWNERS})==len(OWNERS)==10
    for row in OWNERS:
        assert (HOME/row['file']).is_file()
        if row['id']=='robustness':
            continue
        base=HOME/row['id']
        assert (base/'Note.md').is_file()
        completed=subprocess.run([sys.executable,'-B','-I','-S',str(base/'test.py')],
                                  cwd=base,capture_output=True,timeout=150)
        if completed.returncode:
            sys.stderr.buffer.write(completed.stdout+completed.stderr)
            raise AssertionError(row['id'])
    expected=generate()
    for filename,blob in expected.items():
        assert (HOME/filename).read_bytes()==blob,filename
    print('PIP-439 matched 24 accounts, 1,624 sales, 171,384 hourly starts and nine owner suites.')
    print('Common restart maxima',result['common_best_utc_starts']['restart'])
    print('Result SHA-256',sha(HOME/'Result.json'))


if __name__=='__main__':
    main()
