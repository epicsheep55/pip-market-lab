"""Isolated verification of the sealed study, controls and the separate failed restart."""
from contextlib import redirect_stdout
from copy import deepcopy
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import io
import json
import runpy

HERE=Path(__file__).resolve().parent
PINS={
    "Plan.md":"d7460d9844e791ff275ed8ee53f129996a8f764cce2e340f67eb92aa77a32a55",
    "simulate.py":"bdc4d67e026824c175be14dac0ec5c68a333f844b7f269f08d005a03b5c4b9e0",
    "Result.json":"80d0f22971a4c17472fad08638e8ae5a182c24da42808793c21f3ebfe21215f4",
    "return/replay.py":"22ac646efaa62a756956042be5fc712463727cbecb1d5adba36c031f9e203cf5",
    "return/Result.json":"31440ce842355ab5f43f561b1ce6b6bd4802d692146b170c25ec5e220074af8b",
    "return/Guard.csv":"fca09b72d291baf64fd8dc0392b8f36b3b2381a38926ee898c84e8ef16ba8736",
}


def need(condition,why):
    if not condition:
        raise ValueError(why)


def load(path):
    return json.loads((HERE/path).read_bytes())


def module(path):
    return runpy.run_path(str(HERE/path))


def adversarial(sim):
    funds,coins=sim["read_inputs"]()
    tape=sim["panel"](funds,coins)
    refusals=[]
    def blocked(name,fn,want):
        try:
            fn()
        except sim["Incomplete"] as exc:
            need(str(exc)==want,"unexpected failure")
            refusals.append(name)
        else:
            raise ValueError("accepted "+name)
    bad_funds=deepcopy(funds)
    del bad_funds[tape[-1]["fund_out"]]["QQQ"]
    blocked("missing terminal QQQ",lambda:sim["panel"](bad_funds,coins),"Invalid execution or support")
    bad_coins=deepcopy(coins)
    del bad_coins["BTC"][tape[15]["coin_in"]]
    blocked("missing BTC entry",lambda:sim["panel"](funds,bad_coins),"Missing execution or support")
    with localcontext() as ctx:
        ctx.prec=52
        def account(history,policy="Guard"):
            return sim["simulate"](history,40000,"Base",policy)
        for side,message in enumerate(("Unsupported entry","Unsupported exit")):
            broken=deepcopy(tape)
            vol=list(broken[0]["volume"]["ETH"])
            vol[side]=D("0.00000001")
            broken[0]["volume"]["ETH"]=vol
            blocked("low ETH support "+str(side),lambda:account(broken),message)
        # Leave all data up to 2026-05 unchanged. The last adjusted close alone moves.
        perturbed=deepcopy(tape)
        perturbed[-1]["sell"]["SPY"]*=D("0.5")
        for policy in ("Monthly","Lock","Hold"):
            a,b=account(tape,policy)[1],account(perturbed,policy)[1]
            need(a[:-1]==b[:-1] and a[-1]["after_cost"]!=b[-1]["after_cost"],"future mark leak")
        need(account(tape)==account(perturbed),"retired path saw future mark")
    return refusals


def followup():
    raw,ledger=module("return/replay.py")["replay"]()
    need(raw==load("return/Result.json") and ledger==(HERE/"return/Guard.csv").read_bytes(),"restart receipts")
    missing=module("reference/cash.py")["verify"]()
    m=raw["series"]
    need((m["first"],m["last"],m["sessions"])==(missing["baseline"],missing["through"],missing["sessions"]),"date disagreement")
    need(all(f["missing"]==253 and f["observed"]==m["nonmissing"][s]==0 and f["adjusted_return"] is None
             for s,f in missing["funds"].items()) and len(missing["funds"])==3,"coverage")
    edges=module("critic/funding_edges.py")["verify"]()
    independent=load("critic/Funding.json")
    threshold={(e["cost"],str(e["target_usd"])):e["sufficient_pct"] for e in edges["examples"]}
    other={(c["start"],c["cost"],c["budget"]):c for c in independent["cases"]}
    need(len(other)==len(raw["snapshots"])==8,"cohort")
    for row in raw["snapshots"]:
        ref=other.pop((row["start"],row["cost"],row["budget_usd"]))
        need(row["stop"]==ref["first_stop"] and row["eligible_return_count"]==0,"return eligibility")
        for policy in ("guard","monthly"):
            ours,theirs=row[policy],ref[policy]
            for a,b in (("terminal_usd","cash"),("net_usd","net"),("fees_usd","fees"),("months","months")):
                need(ours[a]==theirs[b],"cash reconciliation")
            for a,b in (("annual_equivalent_pct","annual_pct"),("cumulative_pct","return_pct")):
                need(abs(D(ours[a])-D(theirs[b]))<=D(".00000051"),"compounding")
        if row["stop"] is None:
            continue
        need(row["credited_usd"]==row["principal_reused_usd"]=="0.00" and row["earned_usd"] is None,"surplus")
        need(row["control_cash_end_usd"]==row["conditional_cash_end_usd"]==ref["guard"]["cash"],"control")
        for a,b in (("settlement_assumed_by","settlement_by_us_session"),("from_date","first_day"),
                    ("through_date","last_day"),("sole_fifth_session","next_fifth_us_session")):
            need(row[a]==ref["window"][b],"window chronology")
        for k in ("25","100"):
            need(row["first_sufficient_pct_at_four_places"][k]==threshold[row["cost"],k] and
                 row["required_net_pct_on_locked_cash"][k]==ref["hurdles"][k]["pct"],"target")
        for a,b in (("lock_only_principal_recovery","principal"),("lock_only_prior_peak_recovery","previous_peak")):
            r,s=row[a],ref["recovery"][b]
            need((r["month"],r["lock_usd"],r["excess_vs_guard_usd"])==(s["month"],s["cash"],s["gain_since_stop"]),"recovery")
        need(row["lock_only_terminal_excess_usd"]==ref["recovery"]["final_minus_stopped"],"control gap")
    need(not other,"unmatched restart cases")
    return dict(guard_rows=raw["guard_months"],missing_money_market_marks=m["sessions"]*len(m["nonmissing"]),
                funded_reentries=raw["simulated_reentries"],threshold_pairs=len(threshold),earnings_usd=None)


def verify():
    for path,pin in PINS.items():
        need(sha256((HERE/path).read_bytes()).hexdigest()==pin,path)
    owners=load("Owners.json")
    need(len(owners)==3 and {o["id"] for o in owners}=={"challenge","reference","critic"} and
         all((HERE/o["file"]).is_file() for o in owners) and len({o["file"] for o in owners})==3,"ownership")
    sim=module("simulate.py")
    output=io.StringIO()
    with redirect_stdout(output):
        sim["main"]()
    study=load("Result.json")
    need(len(output.getvalue().splitlines())==1 and json.loads(output.getvalue())==study,"one-object protocol")
    need(study["orders"]==0 and study["research_only"] is True and not study["all_improved"]
         and not study["all_income_benchmarks"],"study boundaries")
    small=[r for r in study["cases"] if r["budget_usd"]==8]
    need(len(small)==24 and all(r["terminal_usd"]=="8.00" and r["simulated_buys"]==r["simulated_sales"]==0 and
         r["below_minimum"]==({"Hold":4,"Cash":0}.get(r["policy"],4*r["months"])) for r in small),"small budget")
    ref=module("reference/verify.py")["verify"]()
    independent=module("critic/verify.py")["verify"]()
    need(independent==load("critic/Check.json") and independent["discrepancies"]==0,"independent audit")
    return dict(research_only=True,orders=0,owners=len(owners),cases=independent["account_summaries"],
                monthly_rows=independent["monthly_rows"],discrepancies=independent["discrepancies"],
                missing=study["coverage"]["missing"],schedule_refusals=ref["refused_schedule_checks"],
                adverse_refusals=adversarial(sim),future_perturbation_checks=4,followup=followup(),
                main_sha256=PINS["Result.json"],followup_sha256=PINS["return/Result.json"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
