"""Test only rejected or inconsistent synthetic data through staged quote and dashboard filters."""
from pathlib import Path
import ast
import copy
import json
import math
import re
import subprocess

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "operator" / "staged"
clock = 1800000000
stamp = clock - 10
scope = dict(re=re, math=math, ORIGINAL="original", MARKET="market",
             risk_profile=lambda _: "fixture", browser_limits=lambda _: {},
             public_summary=lambda _: None, public_followups=lambda _: None,
             roster_labels=lambda _: {}, token_links=lambda _: {},
             legacy_roles=lambda _: False, _vote_path=lambda _: None, market_screen=lambda _: {})
# These synthetic rows never invoke package imports, signing, credential or state readers.
scope["__builtins__"] = {k: getattr(__import__("builtins"), k) for k in (
    "any","all","max","min","set","dict","list","tuple","str","int","float","type",
    "bool","len","isinstance","range","abs","sum","zip","sorted","enumerate")}


def select(rel, names):
    path = SRC / rel
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    kept = []
    for item in tree.body:
        if isinstance(item, ast.FunctionDef) and item.name in names:
            kept.append(item)
        elif isinstance(item, ast.Assign) and len(item.targets)==1 and isinstance(item.targets[0], ast.Name) and item.targets[0].id in names:
            kept.append(item)
    assert len(kept) == len(names), rel
    exec(compile(ast.Module(body=kept,type_ignores=[]), str(path), "exec"),scope)


select("agents/proof.py", {"QUOTE_TTL"})
select("core/quote_monitor.py", {"_time","timeout_detail","summarize_quotes","validated_monitor"})
select("dashboard/health.py", {"market_strategy","COVERAGE","SUMMARY_SOURCES","TG_SOURCES","SNIPER_TRIGGERS","review_context","display_source","source_summary","diagnostic"})
select("dashboard/server.py", {"_WORKER","_STATUS","_SCAN","_SOURCES","_public","_records","_scan","_status"})
assert scope["QUOTE_TTL"] == 60
pair = dict(source="live",cycle=7,at=stamp-1,quote_coverage=True,quote_status="Two-way quote checked",
            quote_check="Jupiter two-way quote checked",quote_at=stamp-20,exit_quote_at=stamp-12,votes=[],vetoes=[])
skipped = dict(source="live",cycle=7,at=stamp-1,quote_coverage=False,quote_status="Quote skipped after a failed safety check",votes=[],vetoes=[])
refused = dict(skipped,quote_status="exit unsupported intermediate asset")


def raw(rows, at=stamp):
    status = dict(mode="live",paper=False,cycle=7,at=at,scans=copy.deepcopy(rows),risk_outage=False)
    status["quote_monitor"]=scope["summarize_quotes"](status)
    return status


cases=[]
def review(ident, status, expected_rows, expected_monitor=None):
    before=copy.deepcopy(status)
    public=scope["_status"](status)
    assert status==before, ident
    assert len(public["scans"])==expected_rows,ident
    assert all("quote_at" not in row and "exit_quote_at" not in row for row in public["scans"]),ident
    if expected_monitor is None:
        assert "quote_monitor" not in public,ident
    else:
        assert public["quote_monitor"]==expected_monitor,ident
    cases.append(dict(id=ident,status=public))


for field,value in [("cycle",6),("at",stamp-1),("at",float(stamp)),("fresh_until",clock+29),("complete",True),
                    ("failed",0.0),("requested","1"),("skipped",None),("hidden",True)]:
    status=raw([pair])
    status["quote_monitor"][field]=value
    review("bad-"+field+"-"+type(value).__name__,status,1)
status=raw([pair])
del status["quote_monitor"]["at"]
review("missing-at",status,1)
for field,value in [("cycle",6),("at",stamp+1),("source","mock"),("quote_coverage",1),("quote_at",stamp-35),("exit_quote_at",stamp-22)]:
    status=raw([pair])
    status["scans"][0][field]=value
    review("bad-row-"+field,status,1)
for field,value in [("roster","market"),("votes",{}),("vetoes",True)]:
    status=raw([pair,skipped])
    status["scans"][1][field]=value
    assert scope["validated_monitor"](status)
    review("filtered-"+field,status,1)
status=raw([pair]*7)
review("seventh-row",status,7)
# Exact duplicates count reviewed rows. One deadline is never extended by repetition.
status=raw([pair,pair,skipped,refused])
assert status["quote_monitor"]["requested"]==3 and status["quote_monitor"]["complete"]==2
assert status["quote_monitor"]["fresh_until"]==clock+30
review("repeat-mixed",status,4,status["quote_monitor"])
status=raw([pair],clock+1)
review("future-publication",status,1,status["quote_monitor"])
status=raw([pair|{"quote_check":"exit route misses audited pool"}])
review("visible-disagreement",status,1,status["quote_monitor"])
status=raw([pair|{"quote_check":"exit route misses audited pool\n"}])
review("filtered-disagreement",status,1,status["quote_monitor"])
assert "quote_check" not in cases[-1]["status"]["scans"][0]
# A missing second display field must not borrow another pair's positive check.
early=pair | {"quote_at":stamp-55, "exit_quote_at":stamp-45,"at":stamp-42}
assert early["quote_at"]+scope["QUOTE_TTL"] < clock
for name,detail in (("filtered-mixed","exit route misses audited pool\n"),("blank-mixed","   "),("nonstring-mixed",True)):
    status=raw([early,pair | {"quote_check":detail}])
    review(name,status,2,status["quote_monitor"])
    assert status["quote_monitor"]["fresh_until"]==clock+30
    assert "quote_check" in cases[-1]["status"]["scans"][0]
    assert "quote_check" not in cases[-1]["status"]["scans"][1]
for name,value in (("missing-risk",None),("malformed-risk",0),("text-risk","false")):
    status=raw([pair])
    if value is None:
        del status["risk_outage"]
    else:
        status["risk_outage"]=value
    review(name,status,1,status["quote_monitor"])
js = """
const fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext(Object.create(null),{codeGeneration:{strings:false,wasm:false}});
vm.runInContext(fs.readFileSync('../quote.js','utf8'),ctx,{timeout:500});
const cases=JSON.parse(fs.readFileSync(0,'utf8'));
const results=cases.map(({id,status})=>[id,[1800000000,1800000030].map(now=>ctx.quoteReviewInfo(status,status.scans,true,now))]);
console.log(JSON.stringify(results));
"""
p=subprocess.run(["node","-e",js],cwd=HERE,input=json.dumps(cases),text=True,capture_output=True,
                 encoding="utf8",timeout=10,check=True)
results=dict(json.loads(p.stdout))
assert len(results)==len(cases)
for ident,outputs in results.items():
    for i,out in enumerate(outputs):
        if ident=="repeat-mixed":
            assert out["label"]=="Partial" and out["count"]==2
            assert ("Latest pair expires now" if i else "Latest pair expiry still ahead") in out["note"]
        elif ident=="future-publication" and i:
            # At the second observation, the same publication is no longer in the future.
            assert "Latest pair expiry still ahead" not in out["note"]
        else:
            assert not re.search("Latest pair (?:expiry still ahead|expires now)",out["note"]),ident
        if ident in ("filtered-disagreement","missing-risk","malformed-risk","text-risk"):
            assert out["count"]==1 and "at review" in out["note"],ident
        if ident in ("filtered-mixed","blank-mixed","nonstring-mixed"):
            assert out["count"]==2 and "at review" in out["note"],ident
        assert "approved" not in out["note"].lower(),ident
assert results["future-publication"][0]["label"]=="Unverified"
assert results["visible-disagreement"][0]["label"]=="Unverified"
print("Checked",len(results),"synthetic mismatches and filtering cases.")
