"""Pin only static PIP-93 source. No scanner imports."""
from pathlib import Path
import json,hashlib,sys
here=Path(__file__).resolve().parent
base=here.parents[2]/'pool_proof/review/scratch'
sources='core/models agents/common agents/proof data/creator data/evidence data/feeds data/flow_continuity data/shrine data/volume_windows'.split()
def digest(path):
    assert path==path.resolve() and path.is_file()
    return hashlib.sha256(path.read_bytes()).hexdigest()
def inventory():
    return dict(plan=digest(here/'Plan.md'),script=digest(here/'pin.py'),
                modules={n:digest(base/(n+'.py')) for n in sources})
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
    b=(json.dumps(inventory(),indent=2,sort_keys=True)+'\n').encode()
    out=here/'Inputs.json'
    if sys.argv[1:]==['--pin']:
        with out.open('xb') as f:f.write(b)
    else:assert len(sys.argv)==1
    assert out.read_bytes()==b
    print(digest(out))
