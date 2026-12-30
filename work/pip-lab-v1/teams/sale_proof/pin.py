"""Pin static sources before exercising any selected declarations."""
from pathlib import Path
import hashlib,json,sys

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
SOURCES=['pool_proof/review/scratch','entry_clock/boundary3/scratch']
FILES=('agents/proof agents/risk agents/common core/pipeline core/models core/evidence_status '
       'core/opportunities data/evidence data/shrine data/flow_continuity data/gecko_window '
       'data/volume_windows data/entry_quotes data/feeds data/gmgn data/creator '
       'tests/test_shrine tests/test_flow_evidence tests/test_gecko_window tests/test_attributed_flow '
       'tests/test_evidence_schedule tests/test_shrine_rotation').split()


def get(path):
    assert path==path.resolve() and path.is_file()
    return path.read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canon(o):
    return (json.dumps(o,sort_keys=True,indent=2)+'\n').encode()


def pin():
    hashes={d:{n:sha(get(LAB/d/(n+'.py'))) for n in FILES} for d in SOURCES}
    a,b=hashes.values()
    changed=[n for n in FILES if a[n]!=b[n]]
    return canon(dict(files=hashes,changed=changed,plan=sha(get(ROOT/'Plan.md')),pin=sha(get(ROOT/'pin.py'))))


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.flags.no_site
    data=pin()
    target=ROOT/'Inputs.json'
    if sys.argv[1:]==['--pin']:
        with target.open('xb') as f:f.write(data)
    else:assert len(sys.argv)==1
    assert get(target)==data
    print(sha(data),len(FILES),json.loads(data)['changed'])
