"""Read-only synthetic regression. The upstream parser is never executed."""
import ast
from copy import deepcopy
from decimal import localcontext
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HOME=Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((HOME/name).read_bytes())


def code(name):
    return run_path(str(HOME/name))


def full_grid(fixture, analyze):
    a,b=fixture()
    for n,rec in enumerate((a,b)):
        rec.update(monotonic_ns=990+900_000_000_000*n,recent=18,received=21,feed="iex")
        sample=deepcopy(rec["rows"][0])
        for r in rec["rows"]:
            if r["primary"]=="XNAS":
                r.update(sample,symbol=r["symbol"],z="C",ax="V",bx="V",c=["R"],feed="iex")
            else:
                r.update(status="instrument under review",source_utc=rec["observed_utc"],age_ms=0)
    before=deepcopy((a,b))
    out=analyze(a,b)
    with localcontext() as ctx:
        ctx.prec=3
        assert analyze(a,b)==out
    assert (a,b)==before and json.loads(json.dumps(out,allow_nan=False))==out
    b["rows"].reverse()
    assert analyze(a,b)==out
    assert out["research_only"] and out["indicative_only"] and out["eligible"] is False
    assert out["orders"]==out["verified_fills"]==0
    assert out["receipt_gap_ns"]==out["monotonic_gap_ns"]==900_000_000_000
    names=[r["symbol"] for r in a["rows"] if r["primary"]=="XNAS"]
    assert [r["symbol"] for r in out["rows"]]==names and len(names)==18
    s=out["summary"]
    assert s["requested"]==s["matched"]==s["descriptive"]==s["supported"]==s["tighter"]==18
    assert s["held"]==0 and s["reasons"]=={}
    assert s["by_budget"]["8"]==dict(affordable=0,supported=0,resilient=0,positive=0,
                                      flat=0,negative=0,unknown_or_unsupported=18)
    assert s["by_budget"]["40000"]==dict(affordable=18,supported=18,resilient=0,positive=0,
                                          flat=0,negative=18,unknown_or_unsupported=0)
    for r in out["rows"]:
        assert r["eligible"] is False and r["source_gap_ns"]==900_000_000_000
        assert (r["price_change"],r["fees"],r["net"],r["stress_net"])==("-0.02","2.1","-2.12","-2.44")
    # A label that belongs to some other source cannot leak through a rejection.
    sentinel="unapproved_extra_metadata"
    a["unidentified"]=sentinel
    blocked=analyze(a,b)
    assert sentinel not in json.dumps(blocked)
    assert blocked["summary"]["held"]==18 and all(r["net"] is None for r in blocked["rows"])
    del a["unidentified"]
    # Withhold precisely one failed row. No successful comparison can replace it.
    b["rows"][-1].update(status="missing")
    b.update(received=20,recent=17)
    single=analyze(a,b)
    assert single["summary"]["held"]==1 and single["summary"]["supported"]==17
    first=single["rows"][0]
    assert first["symbol"]=="AAPL" and first["net"] is None and first["reasons"]==["second_missing"]
    assert single["rows"][1:]==out["rows"][1:]
    return dict(synthetic=True,slots=21,comparisons=18,fit_8=0,fit_40000=18,
                base_usd_per_alternative="-2.12",stress_usd_per_alternative="-2.44")


def check():
    if not __debug__:
        raise RuntimeError("Run without -O")
    release=read("Release.json")
    assert release["orders"]==release["observed_receipts"]==0 and release["research_only"] is True
    for name,pin in release["files"].items():
        path=HOME/name
        assert path.resolve().is_relative_to(HOME) and digest(path)==pin,name
    assert digest(HOME/"Registration.json")=="d6912831b4c3d169f300bb8b6be1b130ae88d9feb83d652d6d5d439db73bac86"
    registration=read("Registration.json")
    for name,pin in registration["files"].items():
        assert digest(HOME/name)==pin, "Source version changed, review compatibility of "+name
    owners=read("Owners.json")
    assert len(owners)==3 and {r["id"] for r in owners}=={"ideas","residual","critic"}
    assert all(r["file"] in release["files"] and r["task"] for r in owners)
    tree=ast.parse((HOME/"analyze.py").read_bytes())
    allowed={"collections","datetime","decimal","re"}
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):
            assert all(x.name in allowed for x in node.names)
        if isinstance(node,ast.ImportFrom):
            assert node.level==0 and node.module in allowed
    mod=code("analyze.py")
    assert registration["rule_utc"]==mod["RULE_UTC"]
    residual=code("residual/proof.py")["check"]()
    critic=code("critic/check.py")["check"]()
    assert residual==read("residual/Proof.json") and critic==read("critic/Check.json")
    assert residual["clocks"]==dict(cases=35,descriptive=16,supported=10,tighter=8)
    assert len(residual["scope"]["held"])==5 and residual["scope"]["positive_anchor"]==1
    sizes=[len(critic["results"][k]) for k in ("monetary","timing","invalid")]
    sizes.extend(len(critic[k]) for k in ("boundaries","stressed_bid_ticks"))
    assert sizes==[21,17,13,9,3]
    whole=full_grid(code("residual/fixture.py")["fixture"],mod["analyze"])
    return dict(registration=registration["rule_utc"],time_cases=35,proof_cases=6,
                independent_cases=sum(sizes),all_slots=whole,observed_receipts=0,orders=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
