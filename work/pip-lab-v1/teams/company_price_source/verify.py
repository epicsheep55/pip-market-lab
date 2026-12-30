"""PIP-297 local handoff verification only. All output inside this directory."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

base=Path(__file__).resolve().parent
lab=base.parents[1]
if sys.version_info[:2]!=(3,12) or not (sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Python 3.12 -B -I -S required")
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def check(ok,why):
    if not ok:
        raise ValueError(why)
files={}
links=verified=0
for f in sorted(base.rglob("*")):
    if not f.is_file() or f.name=="Handoff.json":
        continue
    check(f.resolve().is_relative_to(base),"file path")
    files[f.relative_to(base).as_posix()]=sha(f)
    if f.suffix==".md":
        for link in re.findall(r'\]\(([^)]+)\)',f.read_text(encoding="utf-8-sig")):
            if link.startswith(("https://","http://","#")):
                continue
            links+=1
            path=(f.parent/unquote(link.split("#")[0])).resolve()
            check(path.is_relative_to(lab) and path.is_file(),link)
    elif f.suffix==".csv":
        with f.open(newline="",encoding="utf-8-sig") as stream:
            rows=list(csv.DictReader(stream))
        check(rows and not any(None in r or None in r.values() for r in rows),f.name)
    elif f.suffix==".json":
        data=json.loads(f.read_bytes())
        if f.parent==base and "inputs" in data:
            for k,h in data["inputs"].items():
                path=(lab/k).resolve()
                check(path.is_relative_to(lab) and sha(path)==h,k)
                verified+=1
            for k,h in data.get("outputs",{}).items():
                path=(base/k).resolve()
                check(path.is_relative_to(base) and sha(path)==h,k)
                verified+=1
check(files["independent/Review.md"]=="af7f73217606564317bd03e86a1535c2a0311b3450c76b99db7889b0d09d767d","independent review changed")
proof=json.loads((base/"Public.json").read_bytes())["summary"]
check(proof["close"]==99 and proof["slots_both_close"]==54,"coverage")
report={"issue":"PIP-297","date_utc":"2026-12-29","contributors":5,"links":links,"pinned_file_checks":verified,
        "coverage":proof,"sha256":files}
out=(json.dumps(report,indent=2,sort_keys=True)+"\n").encode("ascii")
path=base/"Handoff.json"
if not path.exists():
    with path.open("xb") as stream:
        stream.write(out)
check(out==path.read_bytes(),"handoff changed")
print(sha(path),len(files),"files,",links,"links,",verified,"pinned file checks")
