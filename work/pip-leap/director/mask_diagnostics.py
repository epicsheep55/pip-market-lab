"""Inspect four Readiness factors in a closed, anonymous summary only.
This does not re-score original ballots, suggest a looser gate or label a
counterfactual cohort as a trade. Run with support_a_check.py.
"""
from collections import Counter
from itertools import product, combinations
import json
from support_a_check import more, freq

LABELS=("smart","volume","strength","depth")


def examine(sigs):
    if type(sigs) is not dict or not sigs:
        raise ValueError("empty histogram")
    totals=Counter()
    scores=Counter()
    individual=Counter()
    pivotal=Counter()
    absent=Counter()
    counts=Counter()
    pairs=Counter()
    for key,n in sigs.items():
        if (type(key) is not str or len(key)!=4 or set(key)-set("10") or
                type(n) is not int or n<=0):
            raise ValueError("invalid signature")
        factors=[k for k,b in zip(LABELS,key) if b=="1"]
        k=len(factors)
        extra=key[:3].count("1")
        chosen=k>=2
        present=extra>=1
        totals["all"]+=n
        totals["aligned"]+=n*chosen
        totals["extra_present"]+=n*present
        totals["stable"]+=n*(k>=3)
        totals["all_four"]+=n*(k==4)
        totals["discordant"]+=n*(chosen!=present)
        totals["one_without_depth"]+=n*(extra==1 and key[3]=="0")
        scores[k]+=n
        counts[extra]+=n
        for name in factors:
            individual[name]+=n
        for pair in combinations(factors,2):
            pairs["-".join(pair)]+=n
        for i,c in enumerate(key):
            # Verify individual changes against literal one-bit perturbations.
            changed=key[:i]+("1" if c=="0" else "0")+key[i+1:]
            moved=(changed.count("1")>=2)
            if chosen and not moved:
                pivotal[LABELS[i]]+=n
            if moved and not chosen:
                absent[LABELS[i]]+=n
        assert not chosen or present
    assert totals["discordant"]==totals["one_without_depth"]
    assert totals["aligned"]+totals["discordant"]==totals["extra_present"]
    assert totals["aligned"]==scores[2]+totals["stable"]
    assert sum(pivotal.values())==2*scores[2]
    assert sum(absent.values())==3*scores[1]
    assert sum(pairs.values())==scores[2]+3*scores[3]+6*scores[4]
    return dict(counts=totals,frequency=scores,non_depth=counts,marginals=individual,
                lost_on_deletion=pivotal,new_on_gain=absent,pair_intersections=pairs)


def audit():
    supplement=more("route_review/support-a.json")
    a,b=(supplement["groups"][name] for name in ("aligned","comparison"))
    av=freq(a["route"]["signals"])
    bv=freq(b["route"]["signals"])
    assert all(s.count("1")>=2 for s in av)
    assert all(s.count("1")<2 for s in bv)
    assert sum(av.values())==a["reviews"]
    assert sum(bv.values())==b["reviews"]
    result=examine({**av,**bv})
    assert result["counts"]["all"]==188
    assert result["counts"]["extra_present"]==result["counts"]["aligned"]==69
    assert result["marginals"]==dict(smart=21,volume=38,strength=22,depth=188)
    assert result["non_depth"]=={0:119,1:58,2:10,3:1}
    assert result["lost_on_deletion"]==dict(smart=14,volume=33,strength=11,depth=58)
    assert result["new_on_gain"]==dict(smart=119,volume=119,strength=119)
    assert result["pair_intersections"]["smart-volume"]==1
    # The three simultaneous Rug-clearing smart/volume matches are all
    # noncomplete. The sole such aligned review is therefore noncomplete.
    detail=more("route_review/detail-a.json")["counts"]
    assert freq(detail["near"])=={"impact_entry":1,"overlap_entry":1,"incomplete_entry":1}
    assert freq(detail["signals"])==dict(freq(detail["near"]),skip_safety=6)
    assert av["1111"]==1
    routes=freq(a["route"]["all"])
    full=routes["cost"]+routes["full_impact"]
    n_robust=result["counts"]["stable"]
    upper=n_robust-av["1111"]
    assert full==25 and upper==10
    assert full-upper==15
    result["recorded_evidence_bounds"]=dict(
        complete_reviews=full, stable_complete_at_most=upper,
        complete_one_loss_sensitive_at_least=full-upper)
    return result


def synthetic():
    # Exercise the identity independently of the favorable case in block A.
    rows={"".join(s):1 for s in product("01",repeat=4)}
    assert len(rows)==16 and examine(rows)["counts"]["discordant"]==3
    assert examine({"0010":2,"0011":1})["counts"]["discordant"]==2
    assert examine({"1100":3,"0000":5})["counts"]["discordant"]==0
    # Losing a factor in a three-positive row never drops the total below two.
    assert not examine({"1101":3,"0111":4,"1111":1})["lost_on_deletion"]
    for bad in ({},{"1":2},{"0101":True},{"0112":2},{"1000":0},{"1111":1.5}):
        try:
            examine(bad)
        except ValueError:
            continue
        raise AssertionError("invalid evidence was accepted")
    return True


if __name__=="__main__":
    assert synthetic()
    print(json.dumps(audit(),sort_keys=True))
