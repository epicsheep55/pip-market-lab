"""Read-only reproduction under Python 3.12. No transport or study scoring."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
PIN="205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"


def need(ok):
    if not ok:
        raise ValueError("evidence changed")


def result():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site)
    need(sha256((HERE/"collector.py").read_bytes()).hexdigest()==PIN)
    people=json.loads((HERE/"Owners.json").read_bytes())
    need([r["id"] for r in people]==["dataset","coverage","critic"] and
         all(set(r)=={"id","file","task"} and (HERE/r["file"]).is_file() for r in people))
    tests={key:run_path(str(HERE/path))["check"]() for key,path in (
           ("shape","lead/shape.py"),("timing","coverage/check.py"),("adverse","critic/check.py"))}
    need(tests["shape"]["arm_size_controls"]==102 and tests["shape"]["one_atom_nominal_differences_visible"]==204)
    need(tests["timing"]["one_tick_reversals_rejected"]==20 and tests["adverse"]["blocked_completed_rewrites"]==14)
    return dict(collector_sha256=PIN, synthetic_only=True, imported_scanner=False,external_calls=0,
                market_verdict=False,**tests)


def encoded():
    return (json.dumps(result(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def check():
    evidence=(HERE/"Result.json").read_bytes()
    need(evidence==encoded())
    return dict(verified=True,collector_sha256=PIN,result_sha256=sha256(evidence).hexdigest())


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
