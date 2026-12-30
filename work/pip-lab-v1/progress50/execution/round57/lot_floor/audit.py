"""Anonymous counts only. Synthetic pair edits are transient and never exported."""
import json
from collections import Counter
from copy import deepcopy


def _change(event,modify):
    body=json.loads(event["body"])
    modify(body)
    event["body"]=json.dumps(body,allow_nan=False,separators=(",",":")).encode("ascii")


def _edits(clean):
    initial=clean["candidates"][0]
    other=clean["candidates"][1]
    for side in ("buy","sale"):
        idx=initial[side]
        for bad in (other[side],1-idx,None,-1,6,float(idx),bool(idx)):
            t=deepcopy(clean)
            t["candidates"][0][side]=bad
            yield "pointer",t
        for key,value in (("phase","sale" if idx==0 else "buy"),
                          ("candidate",other["id"]),("src",other["mint"]),
                          ("dst",other["mint"]),("raw",clean["events"][idx]["raw"]+1)):
            t=deepcopy(clean)
            t["events"][idx][key]=value
            yield "event",t
        for src in (other[side],1-idx):
            t=deepcopy(clean)
            t["events"][idx]["body"]=clean["events"][src]["body"]
            yield "substitution",t
        for key,value in (("ammKey",other["pool"]),("label","Raydium"),
                          ("inputMint",other["mint"]),("outputMint",other["mint"])):
            t=deepcopy(clean)
            _change(t["events"][idx],lambda q:q["routePlan"][1-idx]["swapInfo"].update({key:value}))
            yield "route",t
        t=deepcopy(clean)
        _change(t["events"][idx],lambda q:q["routePlan"][idx]["swapInfo"].update(ammKey=initial["pool"]))
        yield "route",t
        t=deepcopy(clean)
        _change(t["events"][idx],lambda q:q["routePlan"].reverse())
        yield "route",t
    for key in ("mint","pool"):
        for bad in (None,other[key],initial["pool" if key=="mint" else "mint"]):
            t=deepcopy(clean)
            t["candidates"][0][key]=bad
            yield "identity",t
    for key in ("principal","tokens","back"):
        for bad in (initial[key]-1,initial[key]+1,float(initial[key]),True):
            t=deepcopy(clean)
            t["candidates"][0][key]=bad
            yield "quantity",t
    for amount in (initial["tokens"]-1,initial["tokens"]+1,
                   int(json.loads(clean["events"][0]["body"])["outAmount"])):
        # Preserve the internal resale binding but violate the selected buy minimum.
        t=deepcopy(clean)
        t["candidates"][0]["tokens"]=t["events"][1]["raw"]=amount
        def rewrite(q):
            q["inAmount"]=q["routePlan"][0]["swapInfo"]["inAmount"]=str(amount)
        _change(t["events"][1],rewrite)
        yield "wrong_minimum",t
    t=deepcopy(clean)
    t["candidates"][0].update(buy=1,sale=0)
    yield "both_swapped",t
    t=deepcopy(clean)
    for i in (0,1):
        t["events"][i]["body"]=clean["events"][i+2]["body"]
    yield "both_swapped",t


def check(fixture,seal,adapt):
    baseline=fixture()
    original=seal(baseline)
    exact={"principal":"500000","units":"992600","back":"486374"}

    def read(t,pin):
        frozen=deepcopy(t)
        out=adapt(t,pin)
        assert t==frozen and seal(t)==seal(frozen)
        assert out["admissible"] is out["live_authority"] is False
        assert out["calls"]==out["delay_ms"]==out["verified_trades"]==out["official_credit"]==0
        rows=out["rows"]
        assert len(rows) in (0,3)
        for row in rows:
            assert type(row["kept"]) is type(row["body_ok"]) is bool
            assert row["state"] in ("unavailable","pair_incomplete","provisional")
            assert type(row["reasons"]) is list and row["reasons"]
            if row["body_ok"]:
                assert row["kept"] and row["amounts"]==exact
            else:
                assert row.get("amounts") is None
        return rows

    valid=read(baseline,original)
    assert len(valid)==3 and all(r["body_ok"] for r in valid)
    counts=Counter()
    for kind,t in _edits(baseline):
        altered=seal(t)
        assert altered is not None and original!=altered
        assert not any(r["body_ok"] for r in read(t,original))
        rows=read(t,altered)
        assert not rows or not rows[0]["body_ok"],(kind,counts[kind])
        counts[kind]+=1
    # A lossless JSON reformatting is detectable under the original pin. A
    # replacement pin supports structural review only and grants no evidence.
    rewritten=deepcopy(baseline)
    rewritten["events"][0]["body"]+=b" "
    assert not any(r["body_ok"] for r in read(rewritten,original))
    held=read(rewritten,seal(rewritten))
    assert len(held)==3 and all(r["body_ok"] for r in held)
    assert counts.total()==63
    return dict(mutations=counts.total(),groups=dict(counts),stale_pin_blocks=counts.total()+1,
                resealed_conflict_blocks=counts.total(),structural_controls=2,
                checks=2*counts.total()+3,admissible=0,official_credit=0,verified_trades=0)
