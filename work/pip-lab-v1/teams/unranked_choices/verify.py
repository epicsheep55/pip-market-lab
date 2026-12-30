"""Offline checks for the PIP-130 unranked-name supplement, Python 3.12."""
import csv
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal as D
from pathlib import Path

ROOT=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and __debug__
assert sys.argv[1:] in ([],["--record"])

def records(file):
    with (ROOT/file).open(encoding="utf-8-sig",newline="") as s:
        return list(csv.DictReader(s))

def doc(file):
    return json.loads((ROOT/file).read_text(encoding="utf-8-sig"))

def digest(file):
    return hashlib.sha256((ROOT/file).read_bytes()).hexdigest()

def checks():
    files=["Plan.md","README.md","verify.py","Freeze.json","ScoreLock.json","SourceLock.json",
           "Receipt.json","independent/LogicLock.json","independent/Match.json","independent/Review.md",
           "AP2015/Receipt.json","CNN2022/Receipt.json","independent/Receipt.json"]
    sequence=["Freeze.json","independent/LogicLock.json","ScoreLock.json","SourceLock.json",
              "Receipt.json","independent/Match.json","independent/Receipt.json"]
    t=[dt.datetime.fromisoformat(doc(k)["utc"]) for k in sequence]
    assert all(a<b for a,b in zip(t,t[1:]))
    for f,sig in doc("independent/Receipt.json")["sha256"].items():
        assert digest("independent/"+f)==sig
    for path in ["AP2015/check.py","CNN2022/verify.py","study.py","independent/verify.py"]:
        source=ROOT/path
        subprocess.run([sys.executable,"-B","-I","-S",source.name],cwd=source.parent,check=True)
    links=0
    for path in ["Plan.md","README.md","AP2015/README.md","CNN2022/README.md","independent/Review.md"]:
        source=ROOT/path
        for url in re.findall(r"\]\(([^)]+)\)",source.read_text(encoding="utf-8-sig")):
            if url.startswith(("https://","http://","#")): continue
            target=source.parent/url.split("#")[0]
            if target==ROOT/"Verification.json" and sys.argv[1:]==["--record"]:
                assert not target.exists()
            else:
                assert target.is_file(),(path,url)
            links+=1
    evidence=doc("independent/Match.json")
    assert sum(x["rows"] for x in evidence["reports"].values())==20520
    assert sum(x["fields"] for x in evidence["reports"].values())==51756
    report=doc("Summary.json")
    scenarios=records("Scenarios.csv")
    removals=records("Removals.csv")
    holdings=records("Positions.csv")
    account=records("Annual.csv")
    output={}
    for fee in ("5","20"):
        groups={}
        for included in (True,False):
            group=[r for r in scenarios if r["bps"]==fee and r["case"]=="pair" and
                   ("NVDA" in r["ap"].split())==included]
            assert len(group)==(84 if included else 126)
            assert all(int(r[key])==included for r in group for key in ("hit","low_hit","high_hit"))
            assert all(r["fresh_hits"]=="0" and not r["missing"] for r in group)
            groups["with_2016_NVDA" if included else "without_2016_NVDA"]={
                "count":len(group),"hits":sum(int(r["hit"]) for r in group),
                "minimum":str(min(D(r["year10"]) for r in group)),
                "maximum":str(max(D(r["year10"]) for r in group)),
                "minimum_lower":str(min(D(r["year10_low"]) for r in group)),
                "maximum_upper":str(max(D(r["year10_high"]) for r in group))}

        for scope,name in (("2016","NVDA"),("issuer","NVDA"),("issuer","AMD")):
            group=[r for r in removals if r["bps"]==fee and r["case"]=="pair" and
                   r["ticker"]==name and r["scope"]==scope]
            assert len(group)==(84 if scope=="2016" else 210)
            assert sum(int(r["lost_hit"]) for r in group)==84
            assert all(D(r["removed_end"])<520000 for r in group)
            groups[scope+"_"+name+"_idle"]={"loss_of_hits":84,
                "maximum_tested_ending":str(max(D(r["removed_end"]) for r in group))}
        data=report["costs_bps"][fee]["all"]
        annual=[r for r in account if r["case"]=="all" and r["bps"]==fee]
        lost=sum(D(r["gain"])<0 for r in holdings if r["case"]=="all" and r["bps"]==fee)
        assert lost==23 and len(annual)==10
        assert D(data["high"])<520000 and data["cumulative_hits"]==data["fresh_hits"]==[]
        groups["primary"]={"losing_positions":lost,
           "target_deficit":str(520000-D(data["year10"])),
           "deficit_at_favorable_rounding":str(520000-D(data["high"])),
           "fresh_2025_gain":str(D(annual[-1]["fresh"])-40000),
           "2024_and_2025_share_of_total_gain_pct":
             f"{100*(D(data['year10'])-D(annual[-3]['closing']))/D(data['net']):.2f}"}
        output[fee]=groups
    return {"checked_local_links":links,"independently_compared_fields":sum(r["fields"] for r in evidence["reports"].values()),
            "costs_bps":output,"sha256":{name:digest(name) for name in files}}

if __name__=="__main__":
    actual=checks()
    if sys.argv[1:]==["--record"]:
        with (ROOT/"Verification.json").open("x",encoding="utf-8") as stream:
            json.dump({"utc":dt.datetime.now(dt.UTC).isoformat(),**actual},stream,indent=2)
            stream.write("\n")
    receipt=doc("Verification.json")
    assert dt.datetime.fromisoformat(receipt.pop("utc"))>dt.datetime.fromisoformat(doc("independent/Receipt.json")["utc"])
    assert receipt==actual
    print("Verified both price blocks, all portfolio outputs, the independent comparison, local links and concentration counts.")
