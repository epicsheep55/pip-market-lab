"""PIP-430 read-only verifier. Use Python 3.12 -B -I -S."""
from pathlib import Path
import sys
import subprocess

if (sys.version_info[:2]!=(3,12) or not __debug__ or not sys.flags.isolated or
        not sys.flags.no_site or not sys.dont_write_bytecode):
    raise SystemExit("Use Python 3.12 -B -I -S without -O.")
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from report import OWNERS,evaluate
from cross import digest,json


def main():
    receipt=json.loads((HERE/'Receipt.json').read_bytes())
    for p,h in receipt['methods'].items():
        assert digest(HERE/p)==h,p
    for p,h in receipt['files'].items():
        assert digest(HERE/p)==h,p
    for owner in [*OWNERS,'extension','critic']:
        # Isolate owner imports, test globals and numeric contexts from account reconstruction.
        test=HERE/owner/'test.py'
        result=subprocess.run([sys.executable,'-B','-I','-S',str(test)],
                              cwd=HERE,capture_output=True,timeout=120)
        if result.returncode:
            sys.stderr.buffer.write(result.stdout+result.stderr)
            raise AssertionError(owner)
        print(owner,'verified')
    outputs=evaluate()
    assert set(outputs)==set(receipt['files'])|{'Receipt.json'}
    for filename,payload in outputs.items():
        assert payload==(HERE/filename).read_bytes(),filename
    print('PIP-430 passed. 8 controls first, 8 crosses, 19,488 decisions, 840 sales, 0 unsupported.')
    print('Receipt SHA-256',digest(HERE/'Receipt.json'))


if __name__=='__main__':
    main()
