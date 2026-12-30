"""PIP-287 delivered material checks. Run using Python 3.12 -B -I -S."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from audit import LOCK, check
from study import sha, need, readcsv, save

need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
     sys.dont_write_bytecode and __debug__, "use Python 3.12 -B -I -S")
need(sha(LOCK)=="0f7dbdc1a0a600cbbad2739efef23edd590e637c89c043d76c199aa7225a665c", "supplement seal")
need(check()==json.loads(LOCK.read_bytes())["files"], "source check")
matches = json.loads((ROOT/"independent/Match.json").read_bytes())
confirmed = json.loads((ROOT/"independent/Confirmed.json").read_bytes())
need(not matches["discrepancies"] and not confirmed["mismatches"], "discrepancies")
need(matches["rows"]["Accounts"]==5060 and matches["rows"]["Months"]==2772 and
     confirmed["checked"]["Challenge"]==84 and confirmed["checked"]["Holdings"]==828, "coverage")
need(sha(ROOT/"results/Derived.json")==confirmed["lead"]=="8572af79477d7c35dc17c3d50e80fe1ff2666fb8fec2701167955c5f27801b0d", "derived receipt")
for doc in ("Evidence","Derived"):
    info=json.loads((ROOT/"results"/(doc+".json")).read_bytes())
    for code, digest in info["csv_sha256"].items():
        file=ROOT/"results"/(code+".csv")
        need(sha(file)==digest and len(readcsv(file))==info["counts"][code], "record "+code)
paths = readcsv(ROOT/"results/Accounts.csv")
months = readcsv(ROOT/"results/Months.csv")
for r in readcsv(ROOT/"independent/Pace.csv"):
    strand=[m for m in months if (m["strategy"],m["cost"])==(r["strategy"],r["cost"])]
    years=[m for i,m in enumerate(strand,1) if float(m["closing"])>=40000+4000*i]
    need(len(strand)==126 and len(years)==int(r["months_at_average"]) and
         (years[0]["month"] if years else "")==r["first_month_at_average"],"pace")
need(not any(int(r["hit_both"]) for r in readcsv(ROOT/"results/Pairs.csv")), "target twice")
for cost in ("standard","stress"):
    matches_12=[a for a in paths if a["cost"]==cost and a["strategy"] in ("drift","resize") and a["months"]=="12"]
    matches_16=[a for a in paths if a["cost"]==cost and a["strategy"] in ("drift","resize") and a["months"]=="16"]
    need(len(matches_12)==230 and all(float(a["cash"])<88000 for a in matches_12), "one year")
    need(len(matches_16)==222 and [(a["strategy"],a["start"]) for a in matches_16 if float(a["cash"])>=104000]
         ==[("drift","2025-03")], "sixteen months")
    omissions=[a for a in readcsv(ROOT/"results/Challenge.csv") if a["start"]=="2025-03"
               and a["strategy"]=="drift" and a["cost"]==cost]
    need(len(omissions)==10 and sum(float(a["cash"])<104000 for a in omissions)==(6 if cost=="standard" else 7),
         "followup sensitivity")
    qqq=next(float(a["cash"]) for a in paths if a["cost"]==cost and a["months"]=="126" and a["strategy"]=="qqq")
    need(all(float(a["cash"])>qqq for a in readcsv(ROOT/"results/Omissions.csv") if a["cost"]==cost),"Q comparison")
links=0
for page in ROOT.rglob("*.md"):
    for value in re.findall(r'\[[^]]*\]\(([^)]+)\)',page.read_text(encoding="utf8")):
        dst=(page.parent/unquote(value.split("#")[0])).resolve()
        need(dst.is_relative_to(ROOT.parents[3]) and dst.is_file(), "local document "+value)
        links+=1
need(len(ElementTree.parse(ROOT/"Balances.svg").findall(".//{http://www.w3.org/2000/svg}polyline"))==8, "chart")
need((ROOT/"Balances.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "image")
target=ROOT/"Handoff.json"
sources={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(ROOT.rglob("*"))
         if p.is_file() and p!=target and p.suffix in (".csv",".json",".md",".py",".png",".svg")}
print("Verified",links,"links,",len(sources),"files. Handoff",save(target,dict(links=links,files=sources)))
