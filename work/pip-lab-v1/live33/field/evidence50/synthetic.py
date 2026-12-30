"""Exercise the decision rule without collecting or replaying any observations."""
from pathlib import Path
from runpy import run_path
from copy import deepcopy

D=Path(__file__).resolve().parent
MODULE=run_path(str(D/"interpret.py"))
START,END=MODULE["START"],MODULE["END"]
FIRST=MODULE["OLD"]["FIRST"]
interpret=MODULE["interpret"]


def sample():
    # Only the first publication time and counts come from First.json.
    # Every row-level total and all following cases here are invented.
    packet={}
    for cycle in range(START,END+1):
        delta=cycle-START
        opening=delta==0
        counts=dict(FIRST["counts"])
        if not opening:
            counts.update(now_ms=counts["now_ms"]+1000*delta,requested=2,
                          complete=2,fresh_until_ms=counts["now_ms"]+1000*delta+10)
        rc=dict(matched=3,approved=0,entered=0,ballots=36,maximum_yes=3)
        if not opening:
            rc.update(MIGRATION=1,RUG_GUARD=1,MACRO_CHIEF=1,risk_yes=1,
                      preliminary=1,pair_50=1,pair_82=1,fresh_rows=1)
        item=dict(cycle=cycle,at=FIRST["published"]+delta,counts=counts,skipped=3 if opening else 1,
                  failed=0,label_totals={"exercise":3},row_counts=rc,projected=True,
                  price_marks=True,quote_health=not opening,state="skipped" if opening else "recent",
                  gate="no_checks" if opening else "pass",technical_pass=not opening)
        packet[cycle]=item
    return packet


def proof():
    packet=sample()
    decision=interpret(packet)
    assert decision["first"]["technical"]=="no_checks"
    assert decision["technical_passes"]==[11,12] and decision["later_passes"]==[11,11]
    assert decision["possible_joint_rows"]==[0,11]
    assert decision["observed_totals"]["preliminary"]==11 and decision["observed_totals"]["approved"]==0
    assert decision["status"]=="independent original required"
    assert decision["milestone"]==[1,4] and decision["fresh_sales"]==[0,100]
    forced=deepcopy(packet)
    for cycle in range(START+1,END+1):
        forced[cycle]["row_counts"].update(
            MIGRATION=3,RUG_GUARD=3,MACRO_CHIEF=3,risk_yes=3,preliminary=3,fresh_rows=2)
    certain=interpret(forced)
    assert certain["possible_joint_rows"]==[11,11]
    assert not certain["independent_original_verified"] and certain["credit_added"]==0
    assert not certain["original_candidate_order_retained"] and not certain["live_authority"]
    # A None in slot 1 of the richer projection does not erase First.json.
    missing=deepcopy(packet)
    missing[START]=None
    gaps=interpret(missing)
    assert not gaps["first_overlap"] and gaps["first"]==decision["first"]
    assert gaps["screen_gaps"]==[START] and gaps["earlier_coverage_gap"] is True
    assert gaps["observed_totals"]["n"]==33 and gaps["technical_passes"]==[11,12]
    refused=0
    for key,val in (("projected",False),("label_totals",{}),("unverified_override",True)):
        bad=deepcopy(packet)
        bad[END][key]=val
        try:
            interpret(bad)
        except ValueError:
            refused+=1
    assert refused==3
    return dict(synthetic=True,uncertain_range=decision["possible_joint_rows"],
                certain_range=certain["possible_joint_rows"],held_regardless=True,mutations_rejected=refused)
