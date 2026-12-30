"""Freeze the documented test, independently of the code used to score it."""
from pathlib import Path
from datetime import datetime, UTC
import hashlib, json

D = Path(__file__).resolve().parent
LAB = D.parents[1]
LOCK = D/'protocol.json'
PIN = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def fingerprints():
    assert sha(LAB/'protocol.json')==PIN
    ref=json.loads((LAB/'protocol.json').read_bytes())['data']
    frozen = {'protocol.json':PIN, 'Study.md':ref['spec']}
    frozen.update({'engine/'+f:h for f,h in ref['rules'].items()})
    frozen.update({'inputs/majors.'+k:h for k,h in ref['sources']['majors'].items()})
    for f,h in frozen.items():
        assert sha(LAB/f)==h, f
    return {'PIP20_spec':sha(D/'Protocol.md'),'round1':frozen}
def check():
    assert json.loads(LOCK.read_bytes())['frozen']==fingerprints()
    return sha(LOCK)
if __name__=='__main__':
    if not LOCK.exists():
        payload={'created_utc':datetime.now(UTC).isoformat(),'frozen':fingerprints()}
        with LOCK.open('xb') as f:
            f.write((json.dumps(payload,indent=2,sort_keys=True)+'\n').encode())
    print(check())
