"""Offline IEX second revision audit. No active source path."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json,sys

ROOT=Path(__file__).resolve().parent
PIN="b04feb209cce874acb8f6328408bc478f6d8e9c89ac1229f8b2f2f512f512391"

def need(x):
    if not x:
        raise AssertionError("v2 IEX mismatch")

def pins():
    files=[x for x in ROOT.iterdir() if x.is_file() and x.name!="Receipt.json"]
    for folder in ("coverage","critic"):
        files.extend(x for x in (ROOT/folder).iterdir() if x.is_file())
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(files)}

def proof():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated)
    original=run_path(str(ROOT.parent/"verify.py"))["verify"]()
    need(original["decision"]=="hold_original")
    signature=pins()
    need(signature["Candidate.txt"]==PIN)
    news=run_path(str(ROOT/"news.py"))["check"]()
    quote=run_path(str(ROOT/"coverage/verify.py"))["check"]()
    transport=run_path(str(ROOT/"critic/verify.py"))["check"]()
    need(transport["source_sha"]==news["adapter_sha256"]==quote["adapter_sha256"]==PIN)
    need(news["original_permutations"]==25 and news["combined"]["permutations"]==729)
    need(quote["absent_tape_blocked"]==quote["wrong_tape_blocked"]==21)
    need(transport["framing_rejected"]==4 and transport["contradictory_mime_admitted"]==2)
    return dict(research_only=True,adapter_sha256=PIN,orders=0,network_calls=0,
                findings="duplicate_mime_hold",news=news,quotes=quote,transport=transport,pins=signature)

def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verify():
    data=(ROOT/"Receipt.json").read_bytes()
    obj=json.loads(data)
    need(obj["pins"]==pins() and data==encode())
    return {k:v for k,v in obj.items() if type(v) is not dict}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
