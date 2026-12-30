"""Verify the two released supplements against prior aggregate counts only."""
from pathlib import Path
from fractions import Fraction as F
from collections import Counter
import hashlib
import json
from veto_crosswalk_a import APPROVED, read, cnt
from support_bounds import amounts, identity_example

EXTRA={
  "route_review/detail-a.json": "2d7dec2c77ebfedb9694efa7254ce31b4d04ecf2b2c37c00e16b0625e8cbc40e",
  "route_review/support-a.json": "d9329ffd5f7beee34dadac499c2800556de7152ba397ae1e2b28cb7e44288082"
}


def more(name):
    raw=(Path(__file__).resolve().parent.parent/'architecture'/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==EXTRA[name]
    return json.loads(raw)


def tally(table):
    return sum(e["checks"] for e in table.values())


def freq(d):
    return {k:v["checks"]for k,v in d.items()}


def reconcile():
    a,b,c=map(read,APPROVED)
    detail,support=map(more,EXTRA)
    assert detail["base"]==APPROVED["route_review/period-a.json"]
    assert support["input"]==EXTRA["route_review/detail-a.json"]
    p=detail["counts"]
    assert detail["n"]==tally(p["outcome"])==3076
    assert tally(p["detail"])==219
    assert tally(p["rug"])==864 and tally(p["permitted"])==863
    assert tally(p["near"])==3 and tally(p["signals"])==9
    assert freq(p["near"])=={"impact_entry":1,"incomplete_entry":1,"overlap_entry":1}
    assert all(freq(p["near_missing"]).get(k)==3 for k in ("X_SENTIMENT","TG_SCANNER","DEV_WATCHER"))
    assert freq(p["rigid"])=={"7":695,"8":165,"9":3}
    assert 165+2*3==171
    # Both classifications on the same review must not be added twice.
    q=freq(p["outcome"])
    both=q["overlap_entry"]+q["overlap_exit"]
    incompatible=q["unsupported_entry"]+q["unsupported_exit"]+both
    bad_impact=q["full_impact"]+q["impact_entry"]+both
    assert (both,incompatible,bad_impact)==(215,324,705)
    neither=q["incomplete_entry"]+q["inconsistent_entry"]+q["other_pool_entry"]
    skipped=q["skip_safety"]+q["skip_sale"]
    assert bad_impact+incompatible-both+q["cost"]+neither+skipped==3076
    w=a["stats"]
    full=support["groups"]
    signatures={}
    factors=Counter()
    observations=0
    stamp={}
    for name,group in full.items():
        route=group["route"]
        n=group["reviews"]
        assert tally(route["all"])==tally(route["signals"])==tally(route["factors"])==n
        assert not route["risk"] and not route["both"]
        assert freq(route["liquidity"])=={"cost":cnt(route["all"],"cost")}
        # The original index assigns weight one to the first displayed bit.
        for bits,s in route["signals"].items():
            assert len(bits)==4 and set(bits)<={"0","1"}
            k=str(int(bits[::-1],2))
            assert k not in signatures
            signatures[k]=s["checks"]
            factors[str(bits.count("1"))]+=s["checks"]
        observations+=n
        eps=group["episodes"]
        px=eps["price"]
        m=px["seen"]
        total=px["eligible"]
        assert total==m+px["missing"] and eps["kept"]+eps["skipped"]==n
        assert eps["kept"]==total+eps["status"].get("time",0)
        assert eps["status"]["seen"]==m and eps["status"]["absent"]==px["missing"]
        assert F(px["lower_positive"])==F(100*px["positive"],total)
        assert F(px["upper_positive"])==F(100*(px["positive"]+px["missing"]),total)
        bins=[m-px["positive"], px["positive"]-px["one"], px["one"]-px["four"],
              px["four"]-px["seventeen_half"], px["seventeen_half"]]
        assert min(bins)>=0 and sum(bins)==m
        assert bins==([6,0,1,4,0] if name=="aligned" else [9,1,2,5,1])
        fields=[F(px[key]) for key in ("mean","omit_best","median")]
        mu,trim,mid=fields
        best=m*mu-(m-1)*trim
        assert (best>F(35,2))==(px["seventeen_half"]>0)
        stamp[name]=dict(n_known=m, eligible=total, missing=px["missing"], votes=bins,
                         mean=mu, median=mid, best=best, after_removing_one_best=trim)
        if name=="aligned":
            stamp[name].update(amounts(*fields))
            example=identity_example(*fields)
            stamp[name]["equal_mint_range_low"]=min(x[0]for x in example["arbitrary_group_counts"].values())
            stamp[name]["equal_mint_range_high"]=max(x[1]for x in example["arbitrary_group_counts"].values())
    assert signatures==w["signature"] and factors==w["factors"]
    assert observations==w["whole"]["through_holder"]==188
    assert full["aligned"]["reviews"]==w["whole"]["through_two_plus"]==69
    # Roles are encoded Smart, Volume, Price, Depth. Smart-only here means
    # no Volume approval, regardless of the other two bits.
    bits=freq(full["aligned"]["route"]["signals"])
    sw=sum(n for s,n in bits.items() if s[0]=="1")
    sv=sum(n for s,n in bits.items() if s[1]=="1")
    pair=sum(n for s,n in bits.items() if s[:2]=="11")
    assert (sw,sv,pair)==(21,38,1)
    # Among 863 passing both Rug and Migration the score equals 7+V+W.
    # 165 eights and 3 nines imply 171 total V+W votes. There is just one
    # additional Rug pass and its total score is 1, so only Rug passed.
    assert cnt(b["counts"]["cross"],"1_macro_no")==1
    roles=b["counts"]["roles"]
    N=cnt(roles,"RUG_GUARD")
    marginal=cnt(p["rigid"],"8")+2*cnt(p["rigid"],"9")
    joint=cnt(p["rigid"],"9")
    lower=sw-pair+joint
    upper=cnt(roles,"WHALE_TRACKER")-cnt(p["signals"],"skip_safety")
    assert (N,lower,upper,marginal,joint)==(864,23,76,171,3)
    expected=[F(j*(marginal-j),N) for j in range(lower,upper+1)]
    assert min(expected)>joint
    whole=F(cnt(roles,"WHALE_TRACKER")*cnt(roles,"VOLUME_ANALYST"),3076)
    stamp["roles"]=dict(benchmark_whole=whole, joint_whole=tally(p["signals"]),
                        benchmark_rug_bounds=(min(expected),max(expected)), joint_rug=joint)
    # Compare means under equal missing mark assumptions. This is sensitivity
    # algebra only. The groups are neither paired nor randomly assigned.
    first=stamp["aligned"]
    second=stamp["comparison"]
    visible_diff=first["mean"]-second["mean"]
    a0=first["n_known"]*first["mean"]/first["eligible"]
    b0=second["n_known"]*second["mean"]/second["eligible"]
    stamp["contrast"]=dict(
        visible_mean_difference_pp=visible_diff,
        visible_median_difference_pp=first["median"]-second["median"],
        ex_best_each_pp=first["after_removing_one_best"]-second["after_removing_one_best"],
        completed_difference_intercept_pp=a0-b0,
        aligned_missing_coefficient=F(14,25),
        comparison_missing_coefficient=-F(28,46),
        aligned_missing_tie_if_comparison_missing_flat=-F(25,14)*(a0-b0))
    return stamp


if __name__=="__main__":
    print(json.dumps(reconcile(),default=lambda q:round(float(q),12),sort_keys=True))
