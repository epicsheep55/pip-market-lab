"""Necessary evidence states only. No pricing, funding, selection or credit interface."""
from collections import Counter
from itertools import product

# These terms are synthetic stand-ins for independent findings, never authority.
# Left value is native opening status. Right value is the fully reviewed sign.
STATES={
    "refused_free":("refused",0),
    "refused_cost":("refused",-1),
    "refused_unknown_cost":("refused",None),
    "unverified":("unverified",None),
    "open":("admitted",None),
    "pending_refund":("admitted",None),
    "settled_gain":("admitted",1),
    "settled_flat":("admitted",0),
    "settled_loss":("admitted",-1),
}


def tier(slots):
    if type(slots) not in (list,tuple) or len(slots)>3 or any(type(x) is not str or x not in STATES for x in slots):
        raise ValueError("Invalid or replacement case")
    entry=Counter(STATES[s][0] for s in slots)
    settled=Counter(STATES[s][1] for s in slots)
    admission=("demonstrated" if entry["admitted"] else "unsupported" if entry["refused"]==3
               else "unresolved" if entry["unverified"] else "insufficient")
    # Two nonpositive findings already bound positives at one, even if the
    # other case eventually gains. This proves only the stated short screen.
    screen=("disproved" if settled[0]+settled[-1]>=2 else
            "unresolved" if settled[None] else
            "insufficient" if len(slots)<3 else "met")
    return dict(observed=len(slots),unfilled=3-len(slots),admission=admission,net_screen=screen,
                positive=settled[1],nonpositive=settled[0]+settled[-1],unknown_net=settled[None],
                documented_refusals=entry["refused"],reviewed_exits=sum(s.startswith("settled_") for s in slots),
                retained_exposures=sum(s in ("open","pending_refund") for s in slots))


def pilot(rows):
    if type(rows) is not dict or set(rows)!={40,60,80} or any(type(k) is not int for k in rows):
        raise ValueError("Keep all three original target groups, including empty groups")
    by_tier={str(k):tier(rows[k]) for k in (40,60,80)}
    entries=[x["admission"] for x in by_tier.values()]
    effects=[x["net_screen"] for x in by_tier.values()]
    return dict(tiers=by_tier,admission="unsupported" if "unsupported" in entries else
                "demonstrated" if set(entries)=={"demonstrated"} else "withheld",
                net_screen="disproved" if "disproved" in effects else "met" if set(effects)=={"met"} else "withheld",
                profit_established=False,market=[1,4],fresh_sales=[0,100],credit_added=0,live_authority=False)


def proof(grid):
    token={"admitted":"open","refused":"refused_unknown_cost","unverified":"unverified"}
    for sequence,expected in grid:
        assert tier(tuple(token[x] for x in sequence))["admission"]==expected
    examples=0
    for length in range(4):
        for seq in product(STATES,repeat=length):
            result=tier(seq)
            possible_wins=result["positive"]+result["unknown_net"]+result["unfilled"]
            assert (result["net_screen"]=="disproved")==(possible_wins<2)
            assert (result["net_screen"]=="met")==(
                length==3 and result["positive"]>=2 and result["unknown_net"]==0)
            examples+=1
    assert examples==820
    gain="settled_gain"
    good=(gain,gain,"settled_loss")
    scenarios={
        "admission_without_settlement":("refused_free","open","refused_unknown_cost"),
        "three_documented_refusals":("refused_free",)*3,
        "one_large_winner_cannot_compensate":(gain,"settled_loss","refused_free"),
        "delayed_refund":(gain,gain,"pending_refund"),
        "no_tier_cases":(),
        "unverified_source":(gain,gain,"unverified"),
        "complete_screen_only":good,
    }
    outcomes={k:pilot({40:good,60:good,80:seq}) for k,seq in scenarios.items()}
    assert outcomes["admission_without_settlement"]["admission"]=="demonstrated"
    assert outcomes["three_documented_refusals"]["admission"]=="unsupported"
    assert all(outcomes[k]["net_screen"]==v for k,v in zip(scenarios,
               ("withheld","disproved","disproved","withheld","withheld","withheld","met"),strict=True))
    for bad in ({40:good},{40:good,60:good,80:good+(gain,)},{40:good,60:good,80:("build_reference",)}):
        try:
            pilot(bad)
        except ValueError:
            continue
        raise AssertionError("Admitted a missing group, replacement slot or reference case")
    return dict(sequence_checks=examples,independent_opening_grid=len(grid),
                examples={k:{x:r[x] for x in ("admission","net_screen")} for k,r in outcomes.items()})
