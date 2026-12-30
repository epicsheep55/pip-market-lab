"""PIP-178 receipts, archived inputs and evidence link check."""
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote
import json
import re
import sys

BASE = Path(__file__).resolve().parent
OUT = BASE / "Release.json"


def audit(cmd):
    if not __debug__ or sys.version_info[:2] != (3,12) or cmd not in ("build","check"):
        raise ValueError("Use Python 3.12 -B and build or check")
    files = sorted(p for p in BASE.rglob("*") if p.is_file() and p != OUT)
    hashes = {p.relative_to(BASE).as_posix():sha256(p.read_bytes()).hexdigest() for p in files}
    for name in ("Verification.json","Freeze.json","critic/Challenge.json","critic/Attrition.json","timing/Receipt.json"):
        path = BASE / name
        for filename,expected in json.loads(path.read_bytes())["sha256"].items():
            assert sha256((path.parent/filename).read_bytes()).hexdigest()==expected, (name,filename)
    links=0
    for path in files:
        if path.suffix != ".md":
            continue
        for ref in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
            if ref.startswith(("https:", "http:", "#")):
                continue
            p = path.parent / unquote(ref.split("#")[0])
            assert p.is_file() or (p==OUT and cmd=="build"), (path,ref)
            links+=1
    for owner in ("timing","critic","reproduction"):
        assert owner+"/Receipt.json" in hashes
    release = dict(task="PIP-178", utc=datetime.now(UTC).isoformat() if cmd=="build" else json.loads(OUT.read_bytes())["utc"],
                   contributors=["creative_protect","reproduction","timing","critic"],candidate="Wait",
                   primary_names=["BNB","BTC","ETH"],baskets=220,modeled_paths=2640,
                   primary_sales=[7,5],decision="Do not advance",links=links,sha256=hashes)
    raw=(json.dumps(release,indent=2)+"\n").encode()
    if cmd=="build":
        with OUT.open("xb") as f:
            f.write(raw)
    assert OUT.read_bytes()==raw
    print("PIP-178 verified",len(files),"files,",links,"links")


if __name__=="__main__":
    audit(sys.argv[1])
