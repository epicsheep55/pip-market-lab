"""Compare the two aggregate appendix calculations. No archive reader is used here."""
import argparse
from collections import Counter
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LEAD=HERE.parents[1]/"appendix"
sys.path.insert(0,str(HERE.parent))
from compare import read,sha,converted_admission,position

PINS={"opening":"fb99368ca1466d5e783115a66585e1b607526a359dc16b250f4083190e0813cd",
      "late":"5ad1456bb3e014c04a41e8757e5ccd664896e08a1c8d314ab15fc7d7566ca3ad"}


def setup_cost(profile,mode,rate):
    data=profile["initial_setup"][mode]
    fits=data["within_cap"]
    attempt=dict(rank=1,bridge_needed=True,bridge_if_new=data["bridge"],target=data["target"],
                 target_only_reserve=data["reserve"]-data["bridge"],reserve=data["reserve"],
                 estimate_fits=fits,entry="priced",bought=fits)
    return dict(haircut_bps=profile["cut"],attempts=[attempt],rate=rate,
                hypothetical_fits=int(fits),bought=int(fits),provisional_admitted=0)


def stop(profile,setup):
    row=profile["initial_setup"][setup]
    fee=profile["gas"]
    debit=row["initial_basis"]
    return dict(opening_debit=debit,required_gross=(85*debit)//100+fee+1,
                maximum_gross=row["initial_maximum"]+fee,possible=row["possible_stop"])


def instant(profile):
    info={p["setup"]:p["slots"][0].get("after") for p in profile["paths"]
          if p["policy"]=="separate" and p["coverage"]=="strict"}
    immediate=dict(rank=1,entry="priced",haircut_bps=profile["cut"],minimum=589000+2*profile["gas"],
                   rounded_screen=profile["rounded_screen"],delayed_reuse=info["reuse"],
                   delayed_december=info["new"])
    after={}
    for tag,key in (("unchanged","unchanged"),("post_purchase","post_buy")):
        ref=profile["immediate"][tag]
        immediate[key]=dict(state="priced",receipt=ref["receipt"],meets_floor=ref["passed"],
                            meets_rounded=ref["rounded_pass"],reuse_change=ref["reuse_change"],
                            december_change=ref["december_change"])
        remains=620000+ref["december_change"]
        after[key]=dict(reuse=ref["net_after_network"],after_december=remains,december_remaining_95=remains>=589000)
    return immediate,after


def compare():
    counts=Counter()
    bad={}
    hashes={path.name:sha(path) for path in (Path(__file__),HERE.parent/"compare.py",
                                            HERE/"Before.json",HERE/"Plan.md",HERE/"measure_appendix.py")}
    def match(category,first,second):
        counts[category]+=1
        if json.dumps(first,sort_keys=True)!=json.dumps(second,sort_keys=True):
            bad[f"{category}.{counts[category]}"]=dict(independent=first,lead=second)
    for sample,expected in PINS.items():
        path=HERE/(sample+".json")
        if sha(path)!=expected:
            raise ValueError("Independent receipt changed")
        lead=LEAD/path.name
        ours=read(path)
        other=read(lead)
        hashes["independent/"+path.name]=sha(path)
        hashes["lead/"+path.name]=sha(lead)
        match("period",sample+"-"+ours["period"],other["period"])
        match("confirmed", [ours["primary_exact"],True], [other["primary_matched"],other["hindsight_only"]])
        match("admission",converted_admission(ours),other["admission"])
        match("unchanged",[ours["cash"],ours["admitted"]],[other["actual_cash"],other["admitted"]])
        for first,second in zip(ours["starts"],other["names"],strict=True):
            match("ranks",[first["activity_rank"],first["pressure_rank"]],
                  [second["activity_rank"],second["pressure_rank"]])
            for a,b in zip(first["costs"],second["profiles"],strict=True):
                match("conversion",a["cut"],b["haircut_bps"])
                match("peak",a["record"],b["hindsight"])
                match("dated",[setup_cost(a,"october",5080),setup_cost(a,"new",2575)],b["dated"])
                match("stops",{key:stop(a,mode) for key,mode in
                               (("reuse","reuse"),("october","october"),("december","new"))},b["stops"])
                early,fees=instant(a)
                match("immediate",early,b["immediate"])
                match("after_cost",fees,b["after_cost"])
                records={(p["setup"],p["cover"],p["rule"]):p for p in b["paths"]}
                if len(records)!=len(b["paths"]) or len(records)!=8:
                    raise ValueError("Duplicated path")
                for test in a["paths"]:
                    key=(test["setup"],test["coverage"],test["policy"])
                    parent=records.pop(key)
                    independent=position(test["slots"][0])
                    theirs=parent["row"].copy()
                    theirs["gap_count"]=sum(theirs.pop("gaps",{}).values())
                    match("strict_position" if test["coverage"]=="strict" else "observed_position",
                          independent,theirs)
                    match("cash",[test["cash"],test["terminal"],a["passive"]],
                          [parent["cash"],parent["terminal"],parent["passive_sol"]])
                if records:
                    raise ValueError("Unverified path")
    return dict(counts=counts, matches=sum(counts.values())-len(bad), differences=bad,sha256=hashes)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",type=int)
    parser.add_argument("--verify",type=int)
    args=parser.parse_args()
    result=compare()
    rendered=json.dumps(result,indent=2,sort_keys=True)+"\n"
    if args.record is not None:
        with (HERE/f"Agreement-{args.record}.json").open("x",encoding="utf-8",newline="\n") as f:
            f.write(rendered)
    if args.verify is not None and (HERE/f"Agreement-{args.verify}.json").read_text(encoding="utf-8")!=rendered:
        raise SystemExit("Changed agreement receipt")
    print(result["matches"],"matched",len(result["differences"]),"differences")
    print(dict(result["counts"]))
    for label,difference in list(result["differences"].items())[:2]:
        print(label,difference)
    raise SystemExit(int(bool(result["differences"])))
