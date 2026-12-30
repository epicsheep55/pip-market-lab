"""PIP-292. Offline checks of receipts, links, account and endpoint comparisons."""
from pathlib import Path
import csv, io, hashlib, json, re, sys
from urllib.parse import unquote
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
assert __debug__ and sys.version_info[:2]==(3,12)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def raw(name): return (HERE/name).read_text(encoding="utf-8-sig")
def js(name): return json.loads(raw(name))
def rows(name): return list(csv.DictReader(io.StringIO(raw(name))))
def near(a,b): assert abs(float(a)-float(b))<1e-5,(a,b)
n=0
for p in HERE.rglob("*.md"):
    for link in re.findall(r"\]\(([^)\n]+)\)",p.read_text(encoding="utf-8")):
        if link.startswith("https://"): continue
        item=(p.parent/unquote(link.split("#")[0])).resolve()
        assert item.is_relative_to(LAB) and item.is_file(), (p,link)
        n+=1
print("Local report links",n)
receipt=js("Receipt.json")
for path,h in receipt["files"].items(): assert sha(LAB/path)==h, path
for path,h in receipt["outputs"].items(): assert sha(HERE/path)==h, path
addition=js("Additions.json")
for path,h in addition["inputs"].items(): assert sha(HERE/path)==h, path
assert sha(HERE/"Rerank.csv")==addition["sensitivity_sha256"]
assert sha(HERE/"Returns.csv")==addition["issuer_returns_sha256"]
assert len(rows("Returns.csv"))==26
assert len({r["ticker"] for r in rows("Returns.csv")})==23
for scope,count in (("december",24),("same_interval",18)):
    for base in ("original","filtered"):
        selected=[r for r in rows("Rerank.csv") if r["basis"]==base and r["outsider_scope"]==scope]
        assert len(selected)==11 and min(int(r["lost_slots"]) for r in selected)>=1
        assert sum(int(r["lost_slots"]) for r in selected)==count
print("Conditional membership comparisons",len(rows("Rerank.csv")))
dr=js("danaher/Receipt.json")
for path,field in (("Plan.md","plan"),("replay.py","script"),("Accounts.csv","accounts")):
    assert sha(HERE/"danaher"/path)==dr[field]
assert not dr["changed_target_hits"]
for path,table,mapping in [
    ("threshold/Receipt.json","threshold", {"Thresholds.csv":"thresholds","Tradeoff.csv":"frontier","bounds.py":"script","Plan.md":"plan"}),
    ("threshold/Endpoints.json","threshold", {"Cases.csv":"conditional","Ceiling.csv":"ceiling"}),
    ("threshold/FirstYear.json","threshold", {"FirstYear.csv":"output","first_year.py":"script","FirstYear.md":"plan",
                                            "../middle/February.md":"independent_endpoint_sources"}),
]:
    for file,field in mapping.items():assert sha(HERE/table/file)==js(path)[field],file
for path,h in js("threshold/Endpoints.json")["inputs"].items():
    item=HERE/path if path!="ChallengeLots.csv" else HERE.parent/"company_only/results/ChallengeLots.csv"
    assert sha(item)==h,path
results=js("independent/Compared.json")
assert results["filtered"]==results["original"]==920 and results["maximum_error"]["cash"]<1e-5
assert len(rows("danaher/Accounts.csv"))==1840
latest=js("independent/February.json")
assert latest["June_comparisons"]==38 and latest["max_error"]<1e-5
endpoint=rows("threshold/FirstYear.csv")
assert len(endpoint)==8 and all(r["hit_88000"]=="False" and r["hit_104000"]=="True" for r in endpoint)
for r in latest["February"]:
    s,=[x for x in endpoint if x["cost"]==r["cost"] and x["variant"]==r["variant"]]
    near(r["first_year"],s["february"])
    near(r["june"],s["june"])
    near(r["change_after_year"],s["following_four_net"])
print("Independent endpoint comparisons",len(latest["February"]),"and",latest["June_comparisons"])
print("Passed")
