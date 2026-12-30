"""Conditional repeat bounds. Only the registered plan and earlier anonymous Detail are read."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

OP = Path(__file__).resolve().parents[3] / "operator"


def pinned(name, digest):
    data = (OP / name).read_bytes()
    assert sha256(data).hexdigest() == digest
    return data


def repeat_bounds(positions):
    """One slot per mint per position. Track groups, never create identity guesses."""
    prior = (0,0,0)
    counts = {(0,0,0)}
    revisited = {0}
    for first, repeats in positions:
        assert repeats+sum(first) <= 3 and 0 <= repeats <= sum(prior)
        # Any earlier group can recur even if it recurred in a previous position.
        choices = {k for k in product(*(range(min(n,repeats)+1) for n in prior))
                   if sum(k)==repeats}
        counts = {tuple(a+b for a,b in zip(old,new,strict=True)) for old in counts for new in choices}
        # Of this position's repeats, some can be revisiting for the first time.
        revisited = {r+x for r in revisited for x in range(max(0,repeats-r),
                     min(repeats,sum(prior)-r)+1)}
        prior = tuple(a+b for a,b in zip(prior,first,strict=True))
    assert all(sum(state)==sum(n for _,n in positions) for state in counts)
    def limits(values):
        assert values == set(range(min(values),max(values)+1))
        return [min(values),max(values)]
    return dict(first_counts=list(prior), distinct_repeated=limits(revisited),
                after_safety=limits({k[0] for k in counts}),
                after_assigned_40=limits({k[1] for k in counts}),
                after_assigned_60=limits({k[2] for k in counts}),
                after_any_assignment=limits({k[1]+k[2] for k in counts}))


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    plan = pinned("sixty/Plan.md",
        "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860").decode("utf-8-sig")
    assert all(s in plan for s in ("12 original positions","up to three per screen",
        "Reserve each mint on first appearance","600,000 micro-USDC","No resizing",
        "Zero assignments yields no availability estimate"))
    old = json.loads(pinned("study/one/Detail.json",
        "a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f"))
    assert len(old["screens"])==12 and old["halt"] is None
    rows = {(x["position"],x["slot"]):x for x in old["diagnostics"]}
    assert len(rows)==len(old["diagnostics"])==36
    positions, labels, refusal = [], Counter(), Counter()
    for p,event in enumerate(old["screens"],1):
        h = event["health"]
        assert p==event["position"]==h["position"] and h["state"]=="partial"
        assert h["slots"]=="1,2,3" and h["selected"]==3
        groups, repeats = [0,0,0], 0
        for s in (1,2,3):
            x = rows[p,s]
            why, amount, macro, f = x["reason"], x["target_8"], x["macro_observed"], x["flags"]
            assert type(macro) is bool and amount in (400_000,600_000)
            labels[amount,macro] += 1
            if why=="repeat":
                assert not macro and f=={} and not x["rug"]
                repeats += 1
            elif why=="safety_refused":
                assert f["report"] and not macro and not f["safety"] and not f["tape_checked"]
                groups[0] += 1
                refusal[tuple(x["rug"])] += 1
            else:
                assert why=="assigned" and macro and f["macro"] and f["safety"]
                groups[1+(amount==600_000)] += 1
        positions.append((groups,repeats))
    assert labels=={(400_000,False):31,(400_000,True):2,(600_000,True):3}
    assert refusal=={("largest_refused","lp_lock_refused"):2,("contract_refused",):1}
    assert positions[:2]==[([1,0,2],0),([0,0,0],3)]
    assert all(v["measures"] is None for v in old["details"])
    bounds = repeat_bounds(positions)
    assert bounds==dict(first_counts=[3,2,3],distinct_repeated=[3,8],after_safety=[1,21],
                        after_assigned_40=[0,10],after_assigned_60=[3,25],after_any_assignment=[7,27])
    # Extremes for a full twelve-position schedule, separate from the old sample.
    assert repeat_bounds([([3,0,0],0)]+[([0,0,0],3)]*11)["after_safety"]==[33,33]
    assert repeat_bounds([([3,0,0],0)]*12)["after_safety"]==[0,0]
    return dict(plan=dict(positions=12,slots_max=36,assigned_max=36,full_repeat_range=[0,33]),
                prior=dict(repeats=sum(n for _,n in positions),safety_refused=3,
                    macro_absent_40=31,macro_observed_40=2,macro_observed_60=3,**bounds))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
