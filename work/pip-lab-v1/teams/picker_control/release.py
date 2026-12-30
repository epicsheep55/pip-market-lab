"""PIP-202. Verify the study's claims, links and file hashes without replacing files."""
from datetime import datetime,UTC
from pathlib import Path
from urllib.parse import unquote
import csv
import hashlib
import json
import re
import sys

ROOT=Path(__file__).resolve().parent
FINAL=ROOT/"Release.json"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(rel):
    return json.loads((ROOT/rel).read_bytes())


def table(rel):
    with (ROOT/rel).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def verify_report():
    data={(r["phase"],r["sizing"],r["cost"]):r for r in table("Overview.csv")}
    article=(ROOT/"README.md").read_text(encoding="utf-8")
    for key,r in data.items():
        if key[-1]!="lower":
            for field in ("always_long","matched_long","picker_final"):
                assert f'${int(r[field])/1000000:.6f}' in article,(key,field)
    assert len(data)==12
    distribution=table("Distribution.csv")
    for r in distribution:
        if r["comparison"]!="timing" and r["cost"]=="standard" and r["sizing"]=="Growth":
            assert f'${float(r["mean_final"])/1e6:.6f}' in article
    choices={(r["phase"],r["cost"]):tuple(int(r[f]) for f in ("paths","above_cash","without_best_positive"))
             for r in distribution if r["sizing"]=="Growth" and r["comparison"]=="positive"}
    assert choices["validation","standard"]==(300,51,0)
    assert choices["later","standard"]==(20,12,7)
    assert choices["later","stress"]==(20,3,0)
    fixed=table("Constant.csv")
    for cost,expected in (("standard",(11,1)),("stress",(12,0))):
        for size in ("Growth","Flat"):
            part=[r for r in fixed if (r["cost"],r["phase"],r["sizing"])==(cost,"later",size)]
            assert len(part)==12 and expected==(sum(int(r["skipping_effect"])>0 for r in part),
                                               sum(int(r["matched"])>8000000 for r in part))
    paths=table("Paths.csv")
    assert max(int(p["stake_max"]) for p in paths)==700000
    assert sum(int(p["rejected"]) for p in paths if p["sizing"]=="Growth")==0
    for phase,num in (("validation",111),("later",72)):
        assert sum(int(p["rejected"]) for p in paths if p["phase"]==phase and p["cost"]=="stress")==num
    later=data["later","Growth","standard"]
    assert [int(later[x]) for x in ("picker_net","skipping_effect","picking_effect","without_best","without_asset","without_month")]==[210184,-87007,0,-32978,-23992,-7398]
    earlier=data["validation","Growth","standard"]
    assert [int(earlier[x]) for x in ("picker_net","skipping_effect","picking_effect")]==[-617118,0,-625039]
    return len(data)


def release(cmd):
    assert cmd in ("build","check")
    for name,section,parent in [("Freeze.json","sha256",ROOT),("Methods.json","sha256",ROOT),
        ("reproduction/Receipt.json","outputs",ROOT/"reproduction"),
        ("critic/Receipt.json","sha256",ROOT/"critic"),("critic/Reconciliation.json","source_files",ROOT)]:
        for f,expected in load(name)[section].items():
            assert sha(parent/f)==expected,(name,f)
    files=sorted(p for p in ROOT.rglob("*") if p.is_file() and p!=FINAL)
    links=0
    for p in files:
        if p.suffix!=".md":
            continue
        for href in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf-8")):
            if href.startswith(("https:","http:","#")):
                continue
            dest=p.parent/unquote(href.split("#",1)[0])
            assert dest.is_file() or (dest==FINAL and cmd=="build"),(p,href)
            links+=1
    data=dict(task="PIP-202",utc=datetime.now(UTC).isoformat() if cmd=="build" else load("Release.json")["utc"],
              contributors=["creative_protect","reproduction","critic"],basket="broad",
              report_cases=verify_report(),local_links=links,decision="No demonstrated improvement from picking",
              price_calendar="PIP-195 saved broad schedules",sha256={p.relative_to(ROOT).as_posix():sha(p) for p in files})
    raw=(json.dumps(data,indent=2,sort_keys=True)+"\n").encode()
    if cmd=="build":
        with FINAL.open("xb") as f:
            f.write(raw)
    assert FINAL.read_bytes()==raw
    print("PIP-202 release verified",len(files),"files and",links,"local links")


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise RuntimeError("Use Python 3.12 -I -S -B")
    release(sys.argv[1])
