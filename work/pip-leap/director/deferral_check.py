"""Independent check from the published aggregate and invented event times.
No raw review, token or account records are read. The scoring replay cannot
be reproduced from totals. This probes specific consequences and boundaries.
"""
from collections import Counter
from fractions import Fraction as F
from dataclasses import dataclass,replace
from pathlib import Path
import json,hashlib

DATA="f61e6a3d9ace4f47e13e66e5234d3fcec202f22eb6933dadc2448f4c281fb413"
PLAN="e7d0f9daf7737f9d90880d3ff4852ec00b26f72bfce31d2a198c319576aef83a"
SOURCE="15f8c0c90e18ff27770544ce6030b415a7be7f4a6dc7a2a718463e16eebd6710"
WHOLE={"cost","full_impact"}
ASSOCIATED={"unsupported_entry":"unsupported","overlap_entry":"unsupported",
            "impact_entry":"impact"}


def load(name,expected):
    raw=(Path(__file__).resolve().parent.parent/"architecture"/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("unexpected aggregate")
    return raw


@dataclass(frozen=True)
class Point:
    at: int
    end: int
    cycle: int
    tag: str="impact_entry"
    price: int=10000
    liquidity: int=10000
    principal: int=500000
    venue: str="invented-pool-A"


def eligible(prior,candidate,n=2):
    # Synthetic examples have a fixed token, program and currency.
    if n not in (1,2) or len(prior)<n:
        return False
    h=prior[-n:]
    if not 0<=candidate.end-candidate.at<=90:
        return False
    if not all(
         j.venue==candidate.venue and j.principal==candidate.principal>0
         and j.at<candidate.at and 0<=j.end-j.at<=90 and j.cycle<candidate.cycle
         and 0<candidate.at-j.end<=900 for j in h):
        return False
    last=h[-1]
    if candidate.at-last.end>300:
        return False
    if not all(j.tag in ASSOCIATED and ASSOCIATED[j.tag]==ASSOCIATED.get(last.tag)for j in h):
        return False
    p,q=last.price,last.liquidity
    if min(p,q,candidate.price,candidate.liquidity)<=0:
        return False
    return (200*abs(candidate.price-p)<p and 20*abs(candidate.liquidity-q)<q)


def tests():
    a,b,c,d,e=(Point(t,t+1,i) for i,t in enumerate((0,120,421,722,1023)))
    assert eligible([a,b],c)
    assert not eligible([b,d],e)  # c was not run
    assert eligible([c,d],e)      # wrong: treating an omitted outcome as available
    assert eligible([replace(a,tag="unsupported_entry"),replace(b,tag="overlap_entry")],c)
    assert not eligible([a,replace(b,tag="unsupported_entry")],c)
    assert not eligible([a,b],replace(c,at=422,end=423))
    assert not eligible([a,b],replace(c,at=121,end=122))
    assert not eligible([a,b],replace(c,cycle=b.cycle))
    assert not eligible([a,b],replace(c,end=c.at+91))
    assert eligible([a,b],replace(c,end=c.at+90))
    assert not eligible([a,b],replace(c,principal=c.principal+1))
    assert not eligible([a,b],replace(c,venue="invented-pool-B"))
    # An ending time exactly 15 minutes old remains admissible. More does not.
    prior=[Point(0,1,1),Point(750,751,2)]
    assert eligible(prior,Point(901,902,3))
    assert not eligible(prior,Point(902,903,3))
    assert eligible(prior,Point(902,903,3),1)
    for field,delta in [("price",50),("liquidity",500)]:
        for direction in (-1,1):
            for adjustment in (-1,0,1):
                x=10000+direction*(delta+adjustment)
                assert eligible([a,b],replace(c,**{field:x}))==(adjustment<0)
    for tag in ("cost","full_impact","incomplete_entry","unsupported_exit","inconsistent_entry"):
        assert not eligible([a,replace(b,tag=tag)],c)
        assert eligible([a,b],replace(c,tag=tag))
    return dict(accepted_observation_seconds=[421],false_recurrence_second=1023)



def tally(r):
    details=Counter(r["details"])
    assert all(type(z)is int and z>0 for z in details.values())
    assert sum(details.values())==r["n"]
    assert sum(details[k] for k in WHOLE)==r["both"]
    assert sum(details[k] for k in ASSOCIATED)==r["continued"]
    assert r["both"]+r["continued"]+r["other"]==r["n"]
    assert details["cost"]==r["cost_or_clear"]
    return details


def run():
    checks=tests()
    load("defer/Design.md",PLAN)
    record=json.loads(load("defer/period-a.json",DATA))
    assert record["source"]==SOURCE and record["period"]=="a"
    source=json.loads(load("ticket/ticket-a.json",SOURCE))
    t=record["stats"]
    b=Counter(t["before"])
    assert sum(b.values())==t["attempts"]==865
    assert t["reviews"]==t["attempts"]+t["skipped"]==3076
    assert t["invalid"]==t["unconfirmed_amounts"]==0
    assert sum(b[k]for k in WHOLE)==t["both"]==210
    segments=source["groups"]
    a=Counter(segments["aligned"]["outcome"])
    assert t["matched"]==sum(a.values())==69
    assert t["matched_both"]==sum(a[k]for k in WHOLE)==25
    all_hist=Counter(segments["all"]["outcome"])
    assert all_hist-b==Counter(skip_safety=1787,skip_sale=424) and not b-all_hist
    total=t["attempts"]
    base=t["both"]
    after={}
    for tag in ("two","one"):
        group=t[tag]
        rows=group["count"]
        m=group["matches"]
        h=tally(rows)
        v=tally(m)
        assert v<=h<=b and v<=a and h-v<=b-a
        drop=rows["n"]
        cost=rows["both"]
        top=drop-group["without_largest"]
        n=total-drop
        retained=base-cost
        rate_change=100*(F(retained,n)-F(base,total))
        assert rate_change==100*F(base*drop-total*cost,total*n)
        # At most n-m+1 reviews can belong to any single mint if m appear.
        # This bound holds without identifying which mint contributed most.
        largest_match=m["n"]-m["tokens"]+1
        matched_survivor=max(0,m["both"]-largest_match)
        after[tag]=dict(lost_aligned_after_any_one_mint_at_least=matched_survivor,
          attempts=n,complete=retained,omitted=drop,lost=cost,
          lost_aligned=m["both"],lost_cost=rows["cost_or_clear"],
          aligned_reviews_remaining=t["matched"]-m["n"],
          aligned_complete_remaining=t["matched_both"]-m["both"],
          rate_percent=100*F(retained,n),rate_change_pp=rate_change,
          largest_single_mint_omissions=top,
          lost_without_most_frequent_mint=(max(0,cost-top),min(cost,drop-top)),
          strictly_more_pairs_need=cost+1)
    assert after["two"]["rate_change_pp"]>0 and after["one"]["rate_change_pp"]<0
    assert after["one"]["lost_without_most_frequent_mint"]==(2,14)
    assert after["two"]["lost_without_most_frequent_mint"]==(0,3)
    assert after["one"]["lost_cost"]==2 and after["two"]["lost_cost"]==0
    assert after["one"]["lost_aligned"]==4 and after["two"]["lost_aligned"]==0
    assert after["one"]["aligned_reviews_remaining"]==61
    assert after["two"]["aligned_reviews_remaining"]==68
    assert after["one"]["lost_aligned_after_any_one_mint_at_least"]==1
    return dict(synthetic=checks,reported_rate_percent=100*F(base,total),scenarios=after)


if __name__=="__main__":
    print(json.dumps(run(),default=float,sort_keys=True))
