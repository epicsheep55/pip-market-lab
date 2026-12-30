"""Replay initial failures against a pinned text copy. No active adapter dependency."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json,sys

ROOT=Path(__file__).resolve().parent
PIN="9ee2545343c9194822de72671352f8f2add4e9484e95761eac14de33737fe702"

def need(value):
    if not value:
        raise AssertionError("audit version mismatch")

def pins():
    paths=[x for x in ROOT.iterdir() if x.is_file() and x.name!="Receipt.json"]
    for folder in ("critic","coverage"):
        paths.extend(x for x in (ROOT/folder).iterdir() if x.is_file())
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(paths)}

def check():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site)
    signatures=pins()
    need(signatures["First.txt"]==PIN)
    results={}
    for category,path in (("news","news.py"),("revision","revisions.py"),("coverage","coverage/verify.py"),
                          ("transport","critic/verify.py")):
        results[category]=run_path(str(ROOT/path))["check"]()
    need(results["transport"]["source_sha"]==results["coverage"]["adapter_sha256"]==PIN)
    need(results["transport"]["remaining_framing_failures"]==4 and
         results["coverage"]["tape_conflicts_accepted"]==19 and
         len(results["revision"]["order_dependent"])==4 and results["news"]["unattributed_counted"]==8)
    return dict(research_only=True,orders=0,network_calls=0,synthetic=True,
                adapter_sha256=PIN,decision="hold_original",evidence=results,pins=signatures)

def encode():
    return (json.dumps(check(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verify():
    data=(ROOT/"Receipt.json").read_bytes()
    obj=json.loads(data)
    need(obj["pins"]==pins() and encode()==data)
    return {k:v for k,v in obj.items() if k not in ("pins","evidence")}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
