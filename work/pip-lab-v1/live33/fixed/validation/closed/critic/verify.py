"""Read sealed review outcomes and execute only isolated, inert decision branches."""
from __future__ import annotations
import ast
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as Box

STUDY = Path(__file__).resolve().parents[3]/"operator/study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"


def need(ok, name):
    if not ok:
        raise AssertionError(name)


def pinned(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest()==digest, path.name)
    return raw


def drive(coro):
    """All awaited functions in this check must complete without a real event loop."""
    try:
        coro.send(None)
    except StopIteration as completed:
        return completed.value
    raise AssertionError("unexpected I/O or sleep")


def isolate(research):
    root = ast.parse(pinned(STUDY/"release.py",research["code"]))
    def fn(cls, name):
        group, = [n for n in root.body if isinstance(n,ast.ClassDef) and n.name==cls]
        node, = [n for n in group.body if getattr(n,"name",None)==name]
        return node
    collect = fn("Study","collect")
    index, = [i for i,n in enumerate(collect.body) if isinstance(n,ast.If)
              and ast.unparse(n.test)=="tests" and "sleep" in ast.unparse(n)]
    segment = collect.body[index:index+2]
    need(ast.unparse(segment[1])=="reviewed = clocks()", "review placement")
    # Isolate the exact conditional sleep and the following shared clock sample.
    wrapper = ast.parse("async def sample(tests,asyncio,clocks):\n return reviewed").body[0]
    wrapper.body = segment + wrapper.body
    e = dict(__name__="__main__",dataclass=dataclass)
    module = ast.Module([wrapper,fn("Attempt","review"),fn("Attempt","close")],[])
    exec(compile(module,"isolated failure and review branches","exec"),e)
    files = json.loads(pinned(STUDY.parent/"trial02.json",research["trial"]))
    for name,names in [
        ("core/models.py","Candidate MAX_AGE"),
        ("agents/common.py","number fresh vote"),
        ("agents/proof.py","count recent_sale"),
        ("agents/risk.py","MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues rug_guard")]:
        source = pinned(STUDY.parent/"trial02"/name,files[name])
        nodes = [n for n in ast.parse(source).body if
                 (n.targets[0].id if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                  else getattr(n,"name",None)) in names.split()]
        need(len(nodes)==len(names.split()),name)
        exec(compile(ast.Module(nodes,[]),name,"exec"),e)
    return e


def sample(e,count,advance=True):
    calls=[]
    async def synthetic_sleep(seconds):
        calls.append(seconds)
    def tick():
        delta = round(sum(calls)*1_000_000) if advance else 0
        return 1_000_000_000+delta,1_000_000_000_000+delta*1000
    result=drive(e["sample"](dict.fromkeys(range(count)),Box(sleep=synthetic_sleep),tick))
    need(calls==([.035] if count else []),"one wait per nonempty enrollment")
    return result


def counterexample(e):
    """Hold the artificial market constant. Change only time spent in the sleep hook."""
    early = sample(e,1,advance=False)[0]/1e6
    late = sample(e,1)[0]/1e6
    c=e["Candidate"]("asset","LAB",.001,996.,pair="pool",creator="synthetic",
        liquidity_usd=50000.,age_minutes=40.,largest_pct=5.,top10_pct=25.,lp_locked_pct=100.,
        mint_disabled=True,freeze_disabled=True,contract_safe=True,audit_at=995.,
        seller_wallets=1,flow_at=999.,sale_at=880.020)
    def ballot(token,t):
        need(not e["rug_issues"](token,t),"other safety conditions")
        result=drive(e["rug_guard"](Box(token=token,now=t)))
        return result["vote"]
    near=[ballot(c,t) for t in (early,late)]
    control=[ballot(replace(c,sale_at=880.050),t) for t in (early,late)]
    need(near==["YES","NO"] and control==["YES","YES"],"production vote threshold")
    return dict(synthetic_only=True,near_sale_expiry=near,control=control)


def verify():
    seals=json.loads(pinned(STUDY/"Seals.json",SEAL))
    names=["Research","Observations","Detail","Round1","Round2","Round3"]
    data={k:json.loads(pinned(STUDY/"one"/(k+".json"),seals[k+".json"])) for k in names}
    cycles=data["Observations"]["cycles"]
    detail=data["Detail"]
    need(len(cycles)==12 and detail["halt"] is None and detail["authorization"] is False,"closed run")
    for j,previous in enumerate(("Research","Round1","Round2"),1):
        r=data["Round"+str(j)]
        need(r["previous"]==seals[previous+".json"] and
             r["cycles"]==cycles[4*(j-1):4*j] and r["halt"] is None,"round linkage")
    need(detail["terminal"]==seals["Round3.json"],"terminal link")
    e=isolate(data["Research"])
    def keyed(name):
        rows=detail[name]
        result={(r["position"],r["slot"]):r for r in rows}
        need(len(rows)==len(result)==36,name)
        return result
    diag,meta=keyed("diagnostics"),keyed("details")
    waited,groups,other,seen=[],Counter(),Counter(),set()
    failures=0
    for position,cycle in enumerate(cycles,1):
        rows=cycle["rows"]
        need(position==cycle["position"] and len(rows)==3,"cycle")
        n=sum(r["preflight"] is True for r in rows)
        early,late=sample(e,n,False),sample(e,n)
        finishes,reviews=[],set()
        for row in rows:
            key=position,row["slot"]
            need(key not in seen,"duplicate diagnostic")
            seen.add(key)
            d,m=diag[key],meta[key]
            need(len(d["votes"])==12 and d["yes"]==sum(d["votes"].values()) and
                 not d["faults"],"ballot")
            assigned=row["preflight"] is True
            need(assigned==(d["reason"]=="assigned")==bool(row["attempt"]),"enrollment")
            if n:
                groups[d["reason"]]+=1
            else:
                other[d["reason"]]+=1
            if not assigned:
                need(d["yes"]==0 and m["measures"] is None,"other row")
                continue
            need({k for k,v in d["votes"].items() if v}=={"MIGRATION","RUG_GUARD"},"positive votes")
            failure=row["attempt"]
            need(failure["event"]=="entry_refused" and m["measures"] is None,"pre-review refusal")
            for t in (early,late):
                # No production clock, deadline or quote callback should run for these failures.
                item=Box(c=object(),failed=dict(failure))
                need(e["review"](item,t) is item.c and item.allow_at_review is False and
                     e["close"](item)==failure,"failure held across delay")
            failures+=1
            finishes.append(m["finish_ns"])
            reviews.add(m["review_ns"])
        if n:
            need(len(reviews)==1 and len(finishes)==n,"shared review")
            gap,remainder=divmod(reviews.pop()-max(finishes),1_000_000)
            need(not remainder,"exact recorded millisecond interval")
            waited.append([position,gap])
    need(seen==diag.keys()==meta.keys(),"complete join")
    need(waited==[[1,31],[4,46],[7,62],[10,31]],"recorded aggregate gaps")
    need(groups=={"assigned":5,"repeat":6,"safety_refused":1} and failures==5,"scope")
    need(other=={"repeat":22,"safety_refused":2},"non-waited controls")
    return dict(sealed_files=len(names),reviewed=len(seen),waited_by_position_and_last_gap_ms=waited,
                waited_diagnostics=dict(groups),other_diagnostics=dict(other),unchanged_entry_refusals=failures,
                complete_pairs=0,synthetic=counterexample(e))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
