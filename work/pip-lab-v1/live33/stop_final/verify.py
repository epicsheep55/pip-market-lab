"""Independent memory models only. Reviewed switch2.py f2b454f8, never imported."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from critic.module import run as sentinel
from peer_drop.module import run as custody
from generation import run as publication

def run():
    if not __debug__:
        raise RuntimeError("Assertions are required")
    c, s, p = custody(), sentinel(), publication()
    assert s["interrupted_owner_marker_restored"]
    assert p["later_cycle_allowed"] and c["evidence"]["later cycle"]=="first 11, ready 12"
    return dict(marker=s, guard=c, readiness=p)

if __name__=="__main__":
    result = run()
    assert result == run()
    print(json.dumps(result,sort_keys=True))
