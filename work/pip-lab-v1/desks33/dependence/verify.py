"""Reproduce the two separate studies from closed counts and anonymous projections only."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import runpy


HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
SCRIPTS=("Plan.md","Aggregates.md","Breakdown.md","Owners.json","analysis.py","verify.py",
         "controls/day.py","controls/exposure.py","critic/aggregate.py","critic/order.py","critic/disproof.py")


def need(cond,msg):
    if not cond:
        raise ValueError(msg)


def wire(x):
    return (json.dumps(x,indent=2,sort_keys=True,allow_nan=False)+"\n").encode()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def module(name):
    return runpy.run_path(str(HERE/name))


def inputs(windows):
    files=["desks33/Contract.md","day/README.md","day/Plan.md","day/Summary-14.json","day/Audited-14.json",
           "visits/README.md","visits/Plan.md","holder_record/Counts.json","holder_record/README.md",
           "teams/gate_causes/Plan.md"]
    files.extend(f"{study}/window-{i}.json" for study in ("visits","gate") for i in range(5))
    files.extend(f"day/reviews-{i:02d}.json" for i in range(5,14))
    files.extend(f"progress50/steps/{w}/{name}" for w in windows for name in ("Rows.json","Plan.md"))
    return {name:digest(LAB/name) for name in files}


def reference(lib,control,challenge):
    rows=[]
    first=[]
    for name in lib["WINDOWS"]:
        sample=lib["read"]("progress50/steps/"+name+"/Rows.json")
        appeared=set()
        for row in sample:
            need(all(type(row[k]) is bool for k in ("migration","rug","macro","veto","quote")),"incomplete review")
            if row["asset"] not in appeared:
                appeared.add(row["asset"])
                first.append(row)
        need(len(appeared)==control[name]["assets"] and len(sample)==control[name]["rows"],"repeat keys")
        rows.extend(sample)

    def analyze(data,alt):
        yes={name:sum(row[name] for row in data) for name in ("migration","rug","macro")}
        need((len(data),yes["rug"],yes["macro"])==(alt["n"],alt["rug_yes"],alt["macro_yes"]),"risk counts")
        pairs={a+"|"+b:lib["table"](len(data),yes[a],yes[b],sum(row[a] and row[b] for row in data))
               for a,b in combinations(yes,2)}
        need(all(pairs["rug|macro"][k]==alt["rug_macro"][k] for k in ("yy","yn","ny","nn")),"risk table")
        return dict(rows=len(data),yes=yes,pairs=pairs,veto=sum(row["veto"] for row in data),
                    quote=sum(row["quote"] for row in data),macro_reason=dict(Counter(
                        row.get("macro_reason","absent") for row in data)))
    all_stats=analyze(rows,challenge["total"])
    first_stats=analyze(first,challenge["first_per_asset"])
    good=[row for row in rows if row["quote"]]
    need(all(row["migration"] and row["rug"] and not row["macro"] and row["veto"] and
             row["macro_reason"]=="cost" and row["back"]<row["threshold"] for row in good),"quote and cost")
    withheld=[row for row in rows if row.get("quote_reason")=="verified" and not row["quote"]]
    need(all(row["macro_reason"]=="route_impact" for row in withheld),"quote reason conflict")
    return dict(all=all_stats,first_per_asset=first_stats,repeats=len(rows)-len(first),
                first_unit="asset within each of seven separate windows",
                hidden_roles=9,full_vote_tallies=None,verified_label_without_usable_price=len(withheld),
                usable_examples_micro=[{k:row[k] for k in ("amount","back","threshold")} for row in good],
                sales_verified=0,quotes_are_at_review_only=True)


def calculate():
    lib=module("analysis.py")
    records=inputs(lib["WINDOWS"])
    sources={name:digest(HERE/name) for name in SCRIPTS}
    need(records["day/Summary-14.json"]==lib["read"]("day/Audited-14.json")["source"],"day receipt")
    day=lib["day"]()
    d=day["day"]
    exposure=module("controls/day.py")["proof"]()
    independent=module("critic/aggregate.py")["proof"]()
    shortcut=module("critic/order.py")["proof"]()
    points=module("controls/exposure.py")["proof"]()
    missing=module("critic/disproof.py")["proof"]()
    partial=reference(lib,points,missing)
    need(len(day["exact_tables"])+len(day["unresolved_yy_bounds"])==66,"coverage of roles")
    checks=["jointly_yes","jointly_no","disagreements","opportunities","agreement","independent_joint_yes"]
    all_pairs=day["summary"]
    pooled=independent["pooled"]
    need(all(all_pairs[k]==pooled[k] for k in checks) and
         all_pairs["mean_covariance"]==pooled["mean_pair_covariance"] and
         day["window_weighted_mean_covariance"]==independent["within_weighted"]["mean_pair_covariance"],
         "pair count and variance decomposition")
    for ix in independent["windows"]:
        block=day["per_window"][ix["index"]]
        need(all(ix[k]==block[k] for k in checks) and ix["mean_pair_covariance"]==block["mean_covariance"],
             "window variance proof")
    x=exposure["overall"]
    need(x["rows"]==d["rows"] and x["negative"]=={name:x["rows"]-y for name,y in all_pairs["role_yes"].items()},
         "day role and denominator")
    for name,cell in (("MACRO_CHIEF|RUG_GUARD",x["rug_macro"]),("VOLUME_ANALYST|WHALE_TRACKER",x["smart_volume"])):
        a=day["exact_tables"][name]
        need((a["yy"],a["yn"],a["ny"],a["nn"])==
             tuple(cell[key] for key in ("yes_yes","no_yes","yes_no","no_no")),"pair labels")
    ordered=d["ordered_review"]
    need(shortcut["holder_no_among_verified"]==ordered["verified_full_and_holder_no_bounds"] and
         shortcut["approvals_on_first_pool"]==ordered["approvals_on_first_pool"] and
         shortcut["approvals_on_first_20m"]==ordered["approvals_on_first_20m_marks"],"shortcut failure")
    for index,(block,pair) in enumerate(zip(shortcut["windows"],day["full_quote_holder_no_bounds_by_window"],strict=True)):
        if block is None:
            need(index in independent["empty_windows"] and day["per_window"][index]["n"]==0 and
                 exposure["windows"][index]["rows"]==0 and pair==[0,0],"unexplained missing bounds")
        else:
            need(block["rows"]>0 and pair==[block["lower"],block["upper"]],"holder limits")
    prior=lib["read"]("holder_record/Counts.json")["counts"]["ten"]
    need(sum(prior.values())==prior["issuer"]==1 and d["ten_or_more"]-d["approved"]==1 and
         exposure["windows"][4]["ten_plus"]==1 and exposure["windows"][4]["approved"]==0,
         "unverified ten-vote refusal")
    snapshot=dict(lead_day=day,control_day=exposure,independent_variance=independent,shortcut=shortcut,
                  reference_exposure=points,reference_challenge=missing)
    report=dict(
        public_day=dict(coverage=exposure["span"],cycles=x["cycles"],empty=independent["empty_windows"],
                        excluded_out_of_scope=x["excluded"],histogram_zero_to_twelve=x["histogram"],
                        waiting=x["waiting"],waiting_all=x["waiting_all"],
                        issuer_warning_at_ten=prior["issuer"],**d),
        dependence=dict(
            role_yes=all_pairs["role_yes"],observed_pair_opportunities=pooled["opportunities"],
            exact_tables=len(day["exact_tables"]),unresolved_tables=len(day["unresolved_yy_bounds"]),
            joint_yes=pooled["jointly_yes"],joint_no=pooled["jointly_no"],mixed=pooled["disagreements"],
            observed_variance=float(Fraction(pooled["count_variance"])),
            independent_variance=float(Fraction(pooled["independent_variance"])),
            variance_ratio=float(Fraction(pooled["variance_ratio"])),
            positive_windows=independent["positive_windows"],
            covariance_within_weighted=float(Fraction(day["window_weighted_mean_covariance"])),
            identical_decisions=["MACRO_CHIEF","SNIPER_EXEC","EXIT_MANAGER"],
            constant_yes=["POSITION_SIZER"],percentage_is_not_success_probability=True),
        separate_reference=partial,
        disproof="All 11 stored approvals were outside both first-only and 20-minute marked reviews.",
        next_test="Shadow only. Check whether an immutable holder refusal exists before pricing on the same review, without skipping any checks or changing the final decision.",
        limitations=["Window-level pool keys reset. Distinct lifetime assets are unknown.",
                     "No reconstruction of missing ballots, request timing, settled trades or realized proceeds.",
                     "A skipped prerequisite is distinct from a provider failure. No actual savings measured."],
        roadmap=dict(step_one=[1,4],verified_paper_closes=[0,100],new_credit=0,authorized=False))
    receipt=dict(sources=records,methods=sources,day_sha256=sha256(wire(day)).hexdigest(),
                 audit_sha256=sha256(wire(snapshot)).hexdigest(),summary_sha256=sha256(wire(report)).hexdigest())
    return {"Day.json":day,"Audit.json":snapshot,"Summary.json":report,"Receipt.json":receipt}


def verify():
    generated=calculate()
    for name,value in generated.items():
        need((HERE/name).read_bytes()==wire(value),name+" changed")
    return {name:digest(HERE/name) for name in generated}


if __name__=="__main__":
    print(json.dumps(verify(),indent=2))
