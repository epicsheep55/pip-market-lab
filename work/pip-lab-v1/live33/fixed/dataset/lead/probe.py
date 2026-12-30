"""No production data. The identities below are unique memory objects and synthetic tags."""
from copy import deepcopy
from pathlib import Path
import json
import runpy

HOME = Path(__file__).resolve().parents[1]
D = runpy.run_path(str(HOME/"diagnostic.py"))
extract = D["extract"]
need = D["need"]


def pair(source="build"):
    identity = dict(ticket=object(),run=object(),cycle=777,slot=2,source=source,
                    asset="fictional-asset",pool="fictional-pool")
    a = dict(**identity, side="entry",phase="accepted",at=900,end=901,debit=500000,minimum=987654)
    b = dict(**identity, side="exit",phase="accepted",at=911,end=912,debit=987654,minimum=481234)
    s = dict(**identity, plan_amount=.50,reference_only=True,quote_full=True,quote_coverage=True,
             quote_status="Two-way quote checked",quote_at=900,exit_quote_at=911,
             status_quote_at=900,status_exit_quote_at=911,entry_quote_raw=500000,
             tokens_quote_raw=987654,return_quote_raw=481234,quote_pool=identity["pool"],
             quote_mint_in_scope=identity["asset"],review_at=960,published_at=960,observed_at=960)
    return s,[a,b]


def failure(source,side,phase,why,split=None):
    scan,legs=pair(source)
    if side=="entry":
        legs.pop()
    legs[-1].update(phase=phase,minimum=None,split=split)
    for field in ("quote_at","exit_quote_at","status_quote_at","status_exit_quote_at",
                  "entry_quote_raw","tokens_quote_raw","return_quote_raw"):
        scan[field]=None
    scan.update(quote_status=side+" "+why,quote_coverage=False,quote_full=False,
                quote_pool="",quote_mint_in_scope="")
    return scan,legs


def bounded(observation):
    need(set(observation)==set(D["invalid"]()))
    need(all(k in {"cycle","slot","entry_units"} or type(v) in (bool,str)
             for k,v in observation.items()))
    encoded=json.dumps(observation,sort_keys=True)
    for token in ("fictional", "987654","481234","private-example","object at","quote_status"):
        need(token not in encoded)


def check():
    refused, expired, unknown, pairs = 0,0,0,0
    for source in ("order","build"):
        scan, legs = pair(source)
        fresh = extract(scan,legs)
        bounded(fresh)
        need(fresh["result"]=="pair" and fresh["fresh_at_observation"] and fresh["quantity_matched"]
             and fresh["pair_fresh_at_review"] and fresh["both_clocks_matched"])
        scan["observed_at"]+=0.000001
        later=extract(scan,legs)
        need(later["result"]=="pair" and not later["fresh_at_observation"] and later["pair_fresh_at_review"])
        pairs+=2
        for side in D["SIDES"]:
            for phase, basis, expected in (
                ("split_refused",dict(bps=None),"bps_null"),
                ("split_refused",dict(bps=False),"bps_type"),
                ("split_refused",dict(bps=0),"bps_nonpositive"),
                ("split_refused",dict(bps=10001),"bps_over_max"),
                ("split_refused",dict(bps=1,candidateSwaps=False),"candidates_type"),
                ("split_refused",dict(bps=1,candidateSwaps=[{"example":"private-example"}]),"candidates_present"),
            ):
                for audited in (True,False):
                    before=deepcopy(basis)
                    detail=D["observe_split"](basis,audited)
                    need(basis==before)
                    r=extract(*failure(source,side,phase,"unsupported route split",detail))
                    bounded(r)
                    need(r["split"]==expected and r["result"]=="refused" and r["leg"]==side
                        and r["hop"]==("audited" if audited else "bridge"))
                    refused+=1
            undetailed=extract(*failure(source,side,"split_refused","unsupported route split"))
            need(undetailed["result"]=="refused" and undetailed["split"]=="unknown")
            unknown+=1
            for stage in ("request","header_invalid","clock_invalid","transfer_expired","age_over_limit"):
                r=extract(*failure(source,side,stage,"stale or invalid response"))
                need(r["result"]==("expired" if stage in ("transfer_expired","age_over_limit") else "stale_or_invalid"))
                need(r["split"]=="unknown" and r["stage"]==stage and r["leg"]==side)
                bounded(r)
                if r["result"]=="expired":
                    expired+=1
                else:
                    unknown+=1
    rejected=0
    def reject(s,legs):
        nonlocal rejected
        result=extract(s,legs)
        need(result==D["invalid"]())
        rejected+=1
    for index,k,value in ((0,"ticket",object()),(0,"run",object()),(1,"cycle",778),(1,"slot",1),
                          (1,"pool","different"),(0,"asset","elsewhere"),(1,"source","order"),
                          (1,"side","entry"),(0,"at",900.0001),(1,"at",910.9),
                          (1,"end",912.0001),(0,"end",912),(1,"debit",987653),
                          (0,"minimum",987653),(0,"debit",820000),(1,"minimum",True),
                          (0,"at",float("nan")),(0,"phase","route")):
        s,legs=pair()
        legs[index][k]=value
        reject(s,legs)
    for key,value in (("quote_at",900.0001),("status_quote_at",900.0001),
                      ("exit_quote_at",911.0001),("status_exit_quote_at",911.0001),
                      ("tokens_quote_raw",987655),("entry_quote_raw",500001),
                      ("return_quote_raw",481235),("quote_pool","another"),
                      ("quote_mint_in_scope","another"),("plan_amount",.82),
                      ("reference_only",False),("quote_full",1),("observed_at",959),
                      ("cycle",True),("quote_coverage",1),("quote_status","private-example")):
        s,legs=pair()
        s[key]=value
        reject(s,legs)
    s,legs=pair()
    reject(s,legs[::-1])
    reject(s,legs*2)
    reject(s,legs[:1])
    reject(s,[])
    second,other=pair()
    reject(s,[legs[0],other[1]])
    s,legs=pair()
    s.update(review_at=960.0001,published_at=961,observed_at=961)
    reject(s,legs)
    reject(*failure("build","exit","header_invalid","stale or invalid response",("bps_null","bridge")))
    reject(*failure("order","entry","split_refused","unsupported route split",("private-example","bridge")))
    reject(*failure("order","entry","split_refused","stale or invalid response"))
    return dict(checked_synthetic_pairs_and_observations=pairs,split_cases=refused,
                expired_response_cases=expired,unattributed_or_invalid_cases=unknown,
                mismatches_rejected=rejected,raw_responses_exported=0,
                actual_observations=0,requests_issued=0)
