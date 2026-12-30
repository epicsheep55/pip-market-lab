from pathlib import Path
from hashlib import sha256
import json,sys

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parents[1]/'pool_proof/review/scratch'
FILES='data/shrine data/evidence data/flow_continuity data/volume_windows data/gecko_window data/creator data/feeds core/models core/pipeline agents/proof agents/common agents/risk tests/test_shrine tests/test_shrine_rotation tests/test_flow_evidence tests/test_attributed_flow'.split()

def data(p):
    assert p==p.resolve() and p.is_file()
    return p.read_bytes()

def digest(b):return sha256(b).hexdigest()
def canon(o):return (json.dumps(o,indent=2,sort_keys=True)+'\n').encode()
def save(name,b,record):
    assert Path(name).name==name
    p=ROOT/name
    if record:
        with p.open('xb') as f:f.write(b)
    assert data(p)==b
    print(name,digest(b))
def pins():
    return canon(dict(files={x:digest(data(BASE/(x+'.py'))) for x in FILES},
                  declaration=digest(data(ROOT/'Plan-A.md')),loader=digest(data(ROOT/'pin.py'))))

if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    assert sys.argv[1:] in ([],['--record'])
    save('Inputs.json',pins(),bool(sys.argv[1:]))
