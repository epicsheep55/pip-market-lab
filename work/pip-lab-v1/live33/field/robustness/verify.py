"""Python 3.12 -B -I -S verify.py. Public records only, with no application imports."""
import sys, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import release, check, FIRST
from coverage import challenge, packet
from boundary import run as sequence_checks
from peer_drop.module import run as link
from critic.module import run as stop
from critic.rollback import run as rollback

def run(size):
    check(__debug__ and sys.version_info[:2]==(3,12),"use Python 3.12 with assertions")
    sequence_checks()
    facts, a, b, c = release(), link(), stop(), rollback()
    check(facts["first"]==a["cycle"]==b["first"]==FIRST, "cycle")
    check(facts["ready"]==a["ready_cycle"]==b["ready"],"readiness")
    check(facts["tests"]==a["tests"]==b["tests"],"test identity")
    check(facts["source_hashes"]==b["files"]==a["custody"]["files"],"source count")
    check(a["generation_guarded"] and not a["generation_in_receipts"],"identity scope")
    check(b["owner_stop_restored"] and not c["installed_alone_sufficient"],"guard outcomes")
    result = dict(release=facts,peer=a,critic=b,rollback=c,risk_controls=challenge(),**packet(size))
    if size==12:
        from packet_link import verify
        result["independent_packet"] = verify(result)
    return result

if __name__=="__main__":
    args=sys.argv[1:]
    check(args in ([],["--first"]), "optional --first only")
    size = 1 if args else 12
    result=run(size)
    path = HERE / ("FirstCheck.json" if size==1 else "Result.json")
    check(result==json.loads(path.read_bytes()),"output mismatch")
    print(json.dumps(dict(verified=True,release=result["release"],scans=result["scans"]),sort_keys=True))
