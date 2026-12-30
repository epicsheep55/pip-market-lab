"""Inspect the released Markdown tables, links and original digests. Python 3.12 -I -S -B."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys

D = Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__


def sha(name):
    return hashlib.sha256((D/name).read_bytes()).hexdigest()


def read(name):
    return (D/name).read_text("utf-8")


def amount(row,key):
    return f"${Decimal(row[key]):,.2f}"


proof = json.loads(read("Receipt.json"))
assert proof["seal"]==sha("Seal.json")
assert sha("Receipt.json")=="3b74d88b0d67615dfc7a2415560cd6d6933fd9f56232826565925684fcd54b7a"
for name,h in proof["outputs"].items():
    assert sha(name)==h
assert sha("review/Agreement.json")=="331435d9b24ddb6269fa5de06fa743ee05bc59daccc2b074be7ae740d67f3e53"
assert json.loads(read("review/Agreement.json"))["mismatches"]==0
assert sha("review/RoundingCheck.json")=="5386d5b65602987be8d34a82bb629f2c080f9de4f855b35bf3554ccdf3a27741"
assert sha("Rounding.json")=="432bcf6abadafdb389f92af1e731084a7ce1c5f178799478bcce1c7cf53c052e"
assert read("Score-1.log")==read("Repeat-1.log")
source = list(csv.DictReader(read("Summary.csv").splitlines()))
rows = {(r["calendar"],r["cost"],r["share"],r["mode"],r["policy"],r["window"]):r for r in source}
assert len(rows)==len(source)==96 and not any(int(r["met_average"]) for r in source)
assert {r["months"] for r in source}=={"","2025-10"}
lines = [line.strip("|").split("|") for line in read("README.md").splitlines()
         if line.startswith(("| Adaptive mix |","| Monthly selection |"))]
seen = set()
for line in lines:
    family,share,charge,*figures = [s.strip() for s in line]
    tag = ({"Adaptive mix":"Adaptive","Monthly selection":"Monthly"}[family],
           {"Ordinary":"standard","None":"free"}[charge],share,"continuous")
    baseline,ideal,tail,full = [rows[tag+t] for t in
         [("all","year"),("oracle","year"),("oracle","next4"),("oracle","full")]]
    expected = [amount(baseline,"end"),amount(ideal,"end"),ideal["sales"],
                amount(ideal,"average_month"),amount(tail,"net"),amount(full,"end")]
    assert figures==expected,(tag,figures,expected)
    seen.add(tag)
assert len(lines)==len(seen)==8
links = 0
for name in D.rglob("*.md"):
    for ref in re.findall(r"\]\(([^)]+)\)",name.read_text("utf-8")):
        link = (name.parent/ref).resolve()
        assert link.is_relative_to(D.parent) and link.exists(),link
        links += 1
pub = dict(rows=8,verified_table_values=48,links=links,all_windows_below_goal=len(rows),
           sha256={f.relative_to(D).as_posix(): sha(f) for f in sorted(D.rglob("*"))
                   if f.is_file() and f.name!="Publication.json"})
data = (json.dumps(pub,sort_keys=True,indent=2)+"\n").encode("ascii")
target = D/"Publication.json"
if not target.exists():
    with target.open("xb") as out:
        out.write(data)
assert target.read_bytes()==data
print("links",links,"publication",sha("Publication.json"))

