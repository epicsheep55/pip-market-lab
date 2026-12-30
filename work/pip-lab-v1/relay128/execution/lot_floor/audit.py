"""PIP-437. Independent invented market, route and authority mismatch tests."""
from collections import Counter
from copy import deepcopy
import json


def _edit(event,edit):
    obj=json.loads(event["body"])
    edit(obj)
    event["body"]=json.dumps(obj,separators=(",",":"),allow_nan=False).encode("ascii")


def check(fixture,inspect):
    counts=Counter()
    def run(p,group,expected=False):
        before=deepcopy(p)
        out=inspect(p)
        assert p==before
        assert out["matched"] is expected, (group,counts[group])
        assert type(out["reasons"]) is list and bool(out["reasons"]) is not expected
        assert all(out[k] is False for k in ("trusted","admissible","live_authority"))
        assert all(out[k]==0 for k in ("official_credit","verified_trades","calls","delay_ms"))
        counts[group]+=1

    for n in (1,2,3):
        run(fixture(n),"control",True)
    run(deepcopy(fixture()),"copy_without_trust",True)

    # Unchanged quantities and prices cannot repair inconsistent market fields.
    for field,values in (("network",("other","Solana")),("venue",("raydium","PumpSwap")),
                         ("quote",("WSOL","USDT")),("pool",(3,1,2.0)),("asset",(3,2,True))):
        for value in values:
            for sections in (("review",),("receipt",),("review","receipt")):
                p=fixture()
                for k in sections:
                    p[k][field]=value
                run(p,"market_join" if len(sections)==1 else "coordinated_market")
        for k in ("review","receipt"):
            p=fixture()
            del p[k][field]
            run(p,"missing_market")
    for field in ("mint","pool"):
        p=fixture()
        candidates=p["trace"]["candidates"]
        candidates[0][field]=candidates[1][field]
        run(p,"target")
    for i,side in enumerate(("buy","sale")):
        other=("sale","buy")[i]
        for field,value in (("side",other),("attempt",1-i),("route_ok",False),("route_ok",1)):
            p=fixture()
            p["receipt"][side][field]=value
            run(p,"direction")
        for field in ("phase","src","dst","body"):
            p=fixture()
            events=p["trace"]["events"]
            events[i][field]=events[1-i][field]
            run(p,"direction")
        for field in ("inputMint","outputMint"):
            p=fixture()
            event=p["trace"]["events"][i]
            _edit(event,lambda body:body.update({field:body["outputMint" if field=="inputMint" else "inputMint"]}))
            run(p,"direction")
        for key in ("inputMint","outputMint","ammKey","label"):
            p=fixture()
            other_market=p["trace"]["candidates"][1]
            value={"ammKey":other_market["pool"],"label":"Raydium"}.get(key,other_market["mint"])
            _edit(p["trace"]["events"][i],
                  lambda body:body["routePlan"][1-i]["swapInfo"].update({key:value}))
            run(p,"target")
        for field,value in (("requested_bps",75),("reported_bps",75),("reported_bps",74.0)):
            p=fixture()
            p["receipt"][side][field]=value
            run(p,"profile")
        p=fixture()
        p["trace"]["events"][i]["slip_bps"]=75
        p["receipt"][side]["requested_bps"]=75
        run(p,"profile")
        for fields in (dict(feeBps=25),dict(feeBps=0,platformFee={"feeBps":0,"amount":"1"}),
                       dict(slippageBps=73)):
            p=fixture()
            _edit(p["trace"]["events"][i],lambda body:body.update(fields))
            run(p,"profile")
    p=fixture()
    r=p["receipt"]
    r["buy"],r["sale"]=r["sale"],r["buy"]
    run(p,"direction")

    # Keeping an otherwise complete record cannot supply a new authority flag.
    for section in ("packet","review","receipt","buy","sale"):
        for field,value in (("trusted",True),("live_authority",True),("admissible",True)):
            p=fixture()
            part=p if section=="packet" else (p[section] if section in p else p["receipt"][section])
            part[field]=value
            run(p,"authority")
    for field,value in (("macro",True),("veto",False),("veto",1)):
        p=fixture()
        p["review"][field]=value
        run(p,"authority")
    assert counts==dict(control=3,copy_without_trust=1,market_join=24,coordinated_market=12,
                        missing_market=10,target=10,direction=21,profile=14,authority=18)
    return dict(checks=counts.total(),groups=dict(counts),held=counts.total()-4,
                copy_matches_without_trust=True,admissible=0,verified_trades=0,calls=0)
