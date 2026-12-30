"""Recompute PIP-32 from synthetic percentages. Imports only review code."""
import csv
from collections import Counter
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha256
import json
from pathlib import Path

from check import M, MIN, ROOT, bid, debit, fee
from rebuild import FEES, PATHS, cases, independent, reserve, test_boundary

STUDY = ROOT.parent
COSTS = dict(base=FEES[0],stress=FEES[1])
DISPLAY_INT = {"step","day","change_pct","units_e8","last_failure_day","floor_pct","shock_pct",
               "conditional_seeds","actual_approved","market_sales","blocked_buys","best_omitted",
               "deletion_seeds"}


def source(name):
    return json.loads((STUDY/name).read_bytes())


def agrees(actual, expected, label):
    assert set(actual)==set(expected), (label,"columns",set(actual)^set(expected))
    for k, val in expected.items():
        assert type(actual[k]) is type(val) and actual[k]==val, (label,k,actual[k],val)


def validate_csv(name, expected):
    with (STUDY/name).open("r",encoding="utf-8",newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows)==len(expected)
    for i,(row, ref) in enumerate(zip(rows,expected)):
        assert set(row)==set(ref)
        for k,x in ref.items():
            if type(x) is int and k not in DISPLAY_INT:
                assert Decimal(row[k])*M == x, (name,i,k)
            else:
                assert row[k]==("" if x is None else str(x)), (name,i,k)


def passive(key,events):
    high,ratio,shock,path,fees,repeated,strict = key
    h = high*M
    c = (50 if high==100 else 900)*M
    surplus = c-reserve(h,ratio)
    if repeated or strict or not surplus:
        return "not_applicable",None,None
    n = bid(surplus,*fees)
    if not n:
        return "below_minimum",c,0
    # Compound exactly in rationals. Quantize only the final price.
    terminal = Q(100)*10**8
    for move in ([shock]+PATHS[path])[:len(events)]:
        terminal *= Q(100+move,100)
    proceeds = n * int(terminal) // (10**10)
    charge = fee(proceeds,*fees)
    left = c - debit(n,*fees)
    if proceeds < MIN:
        return "unresolved",left,max(0,proceeds-charge)
    return "closed",left+proceeds-charge,0


def evaluated(key, events):
    high,ratio,shock,path,fees,repeated,strict = key
    h = high*M
    c = (50 if high==100 else 900)*M
    initial = reserve(h,ratio)
    cost = "base" if fees==FEES[0] else "stress"
    path_name = "gain" if path=="up" else path
    mode = "repeat" if repeated else "no_draw"
    gate_name = "original" if strict else "relaxed"
    case = f"{high}/{ratio}/{shock}/{path_name}/{cost}/{mode}/{gate_name}"
    out = []
    for idx,e in enumerate(events):
        q = e["quantity"]
        lost = e["lost_seed"] if idx else h-c
        cap = min(8*M,e["credit"]//2)
        if e["unresolved"]:
            gate="sale_unresolved"
        elif e["halted"]:
            gate="permanent_halt"
        elif e["failed"]:
            gate="wait"
        elif not e["credit"]:
            gate="no_new_profit"
        elif strict:
            gate="original_cap"
        else:
            gate="fundable" if e["capacity"] else "too_small"
        r = dict(step=idx,day=idx*28,change_pct=([shock]+PATHS[path])[idx],
                 before=e["initial"]+lost, growth_lost=lost,market_budget=e["budget"],
                 debit=e["spend"],units_e8=q,buy_fee=e["spend"]-q,
                 gross=e["gross"] if q else None,
                 sell_fee=(e["gross"]-e["sale"] if e["sale"] else 0),
                 proceeds=e["sale"] if q else None,realized_change=e["net"] or 0,
                 cumulative_income=e["income"],income_peak=e["watermark"],
                 last_failure_day=e["failure_step"]*28,failure_income=e["failure_income"],
                 failure_peak=e["failure_watermark"],increased_lock=e["locked"]-e["start_cash_lock"],
                 high=e["total_high"],locked=e["locked"],cash_before_seed=e["cash"],
                 unpaid_mark=e["mark"]-e["cash"],unused_core_above_basis=max(0,
                 e["cash"]-e["locked"]-(c-initial)-e["next_seed"]),fresh_before_seed=e["credit"],
                 gate=gate,funding_ceiling=cap,conditional_seed=e["next_seed"],
                 remaining_core_cash=e["cash"]-e["next_seed"],permanent_halt=e["halted"])
        assert r["remaining_core_cash"]>=r["locked"]>=initial
        if r["conditional_seed"]:
            assert not r["growth_lost"] and r["day"]>=28+r["last_failure_day"]
            assert r["remaining_core_cash"]>=r["locked"]+(c-initial)
            assert 2*r["conditional_seed"] <= r["fresh_before_seed"]
        if r["growth_lost"]:
            assert not r["fresh_before_seed"] and not r["conditional_seed"]
        out.append(r)
    end = events[-1]
    status = lambda e: "sale_unresolved" if e["unresolved"] else (
        "permanent_halt" if e["halted"] else "complete")
    benchmarks = passive(key,events)
    best = max(range(len(events)),key=lambda i: events[i]["net"] or 0)
    removed = None
    if (events[best]["net"] or 0)>0:
        removed = independent(*key,omit=best)
    row = dict(case=case,milestone=h,floor_pct=ratio,shock_pct=shock,path=path_name,
               costs=cost,mode=mode,order_cap=gate_name,initial_growth=h-c,
               initial_floor=initial,risk_basis=c-initial,ending_floor=end["locked"],
               ending_cash=end["cash"],unsettled_mark=end["mark"]-end["cash"],
               total_mark=end["mark"],peak=end["total_high"],
               largest_drop=max(e["total_high"]-e["mark"] for e in events),
               extra_growth_lost=sum(e["lost_seed"] for e in events),
               peak_credit=max(e["credit"] for e in events),final_credit=end["credit"],
               final_gate=out[-1]["gate"],conditional_seeds=sum(e["next_seed"]>0 for e in events),
               actual_approved=0,market_sales=sum(bool(e["sale"]) for e in events),
               blocked_buys=sum(e["quantity"]==0 and c>initial for e in events),
               market_fees=sum(e["fees"] for e in events),realized_market_net=end["income"],
               status=status(end), min_cash_above_floor=min([c-initial]+[min(
                   e["initial"]-e["spend"]-e["start_cash_lock"],e["cash"]-e["locked"]) for e in events]),
               frozen=end["halted"], passive_state=benchmarks[0], passive_cash=benchmarks[1],
               passive_open_mark=benchmarks[2], best_omitted=best if removed else None,
               deletion_cash=removed[-1]["cash"] if removed else None,
               deletion_mark=removed[-1]["mark"]-removed[-1]["cash"] if removed else None,
               deletion_seeds=sum(e["next_seed"]>0 for e in removed) if removed else None,
               deletion_status=status(removed[-1]) if removed else None,all_cash_control=c)
    return row,out


def audit():
    if not __debug__:
        raise RuntimeError("run without -O")
    raw = source("proof.json")
    identities = source("receipt.json")["sha256"]
    assert set(identities)=={"proof.json","cases.csv","boundaries.csv","events.csv","custody.csv"}
    for name, expected in identities.items():
        assert sha256((STUDY/name).read_bytes()).hexdigest()==expected, name
    for name,expected in raw["sources_at_design"].items():
        if name in ("Protocol.md","Controls.md","model.py","study.py","../core/ledger.py"):
            assert sha256((STUDY/name).read_bytes()).hexdigest()==expected, name
    assert raw["unique_market_observations"]==raw["independently_confirmed_trades"]==raw["qualified_restarts"]==0
    assert raw["synthetic_sequences"]==16
    assert raw["lead"]=="/root/core_lab_lead" and raw["reviewer"]==raw["lead"]+"/floor_reviewer"
    base = {r["case"]:r for r in raw["cases"]}
    assert len(base)==len(raw["cases"])==len(raw["events"])==768
    seen=set()
    examples=[]
    metrics=Counter()
    for key, events in cases():
        row,out=evaluated(key,events)
        case=row["case"]
        agrees(base[case],row,case)
        sequence=raw["events"][case]
        assert len(out)==len(sequence)
        for expected, actual in zip(out,sequence):
            agrees(actual,expected,(case,expected["step"]))
        seen.add(case)
        metrics.update(cases=1,events=len(out),sales=row["market_sales"],
                       unresolved=int(row["status"]=="sale_unresolved"),
                       counterfactual_draws=row["conditional_seeds"],
                       cases_with_draws=int(row["conditional_seeds"]>0),
                       deletions=int(row["best_omitted"] is not None),
                       passive=int(row["passive_state"]!="not_applicable"))
        if case in {"100/80/-50/gain/base/repeat/relaxed","1000/80/0/gain/base/repeat/relaxed",
                    "1000/80/-50/gain/base/repeat/relaxed","1000/90/0/late/base/repeat/relaxed"}:
            examples.append((case,[dict(case=case,**e) for e in out]))
    assert set(base)==set(raw["events"])==seen
    boundaries = set()
    for row in raw["thresholds"]:
        costs = COSTS[row["cost"]]
        ref = test_boundary(costs)
        amount = ref[{"entry":"entry","half_gap":"gap","fresh_min":"min_buy","fresh_full":"full_buy"}[row["test"]]]
        high = row["high"]
        core = {100*M:50*M,1000*M:900*M}[high]
        assert row["core"]==core and row["minimum_budget"]==amount
        assert row["maximum_initial_floor"]==(core-amount if amount<=core else None)
        assert row["shortfall_even_at_zero_floor"]==max(0,amount-core)
        assert row["minimum_seed"]==ref["entry"] and row["free_needed"]==2*ref["entry"]
        boundaries.add((row["high"],row["cost"],row["test"]))
    assert len(boundaries)==len(raw["thresholds"])==16
    for x in raw["custody_stress"]:
        lock=reserve(x["milestone"],x["floor_pct"])
        assert x["initial_floor"]==lock and x["nominal_after_5pct_haircut"]==lock*19//20
        assert x["below_commitment"]==lock-lock*19//20
        assert x["accessible_during_total_outage"]==0 and x["eventual_recovery"] is None
    assert len(raw["custody_stress"])==6
    validate_csv("cases.csv",raw["cases"])
    validate_csv("events.csv",[e for _,trace in sorted(examples,key=lambda o:list(base).index(o[0])) for e in trace])
    validate_csv("boundaries.csv",raw["thresholds"])
    validate_csv("custody.csv",raw["custody_stress"])
    print("PASS",dict(metrics),"16 thresholds, 6 custody stresses and 4 CSVs")


if __name__ == "__main__":
    audit()

