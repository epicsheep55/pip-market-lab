"""Read only by default. Save a new comparison view only to an unused destination."""
import hashlib, json, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
STUDY=HERE.parent/'visual'
PIN='c15e6f863e7366ca5aa7ce0d82352b5c0310f42193c672d6480d880497f90409'
def verify():
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    d=ROOT/'outputs'/'Pip-Strategies'/'HoldingTimes.html'
    assert d.parent.is_dir() and d.resolve()==d
    data=(STUDY/'Study.html').read_bytes()
    r=json.loads((STUDY/'Browser.json').read_bytes())
    assert r['sha256']==hashlib.sha256(data).hexdigest()==PIN
    assert r['offline'] and r['exceptions']==r['external_requests']==0
    assert sum(row['states'] for row in r['widths'])==360
    assert json.loads((STUDY/'Result.json').read_bytes())['sha256']==PIN
    if sys.argv[1:]==['publish']:
        with d.open('xb') as f:
            f.write(data)
    else: assert not sys.argv[1:]
    assert d.read_bytes()==data
    print('Offline study and tested bytes match',PIN)
if __name__=='__main__':verify()
