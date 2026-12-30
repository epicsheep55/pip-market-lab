"""Offline checks compare independently rebuilt statistics and saved evidence. No network."""
import csv
import json
import math
import statistics
import sys
from pathlib import Path
from model import ROOT,fingerprint

def readj(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))
def readc(name):
    with (ROOT/name).open(encoding="utf-8",newline="") as source:
        return list(csv.DictReader(source))

def reconcile():
    count=0
    tied=[]
    def match(a,b):
        nonlocal count
        assert a==b, (a,b)
        count+=1
    def verify(files,prefix=ROOT):
        for name,key in files.items():
            assert fingerprint(prefix/name)==key, name
    s=readj("Summary.json")
    review=readj("independent/Rebuilt.json")
    five=readj("independent/FiveYears.json")
    verify(s["protocols"])
    verify(readj("Evidence.json"))
    verify(review["readers"],ROOT/"independent")
    verify(five["sha256"],ROOT/"independent")
    verify({"acquire.py":readj("Source.json")["acquire_sha256"],"Plan.md":readj("Protocol.json")["plan_sha256"]})
    keyed={(r["cost_bps"],r["rule"]):r for r in s["results"]}
    starts=readc("Starts.csv")
    short=readc("Shorter.csv")
    separate=readc("Separate.csv")
    assert len(starts)==9*69 and len(short)==9*98 and len(separate)==27
    assert separate==[r for r in starts if int(r["start"]) in (1928,1958,1988)]
    assert len(readc("RecentYears.csv"))==99 and len(readc("RecentMonths.csv"))==1170
    src=review["archive"]
    for key,ref in (("months","months"),("industries","industries"),("cells","checked_returns"),("missing_cells","missing")):
        match(s["data"][key],src[ref])
    match(src["sha256"],readj("Source.json")["zip_sha256"])
    match(src["source_bytes"],readj("Source.json")["zip_size"])
    match(src["first"],int(s["data"]["first_month"]))
    match(src["last"],int(s["data"]["last_month"]))
    def subset(f,r):
        return [p for p in starts if int(p["cost_bps"])==f and p["rule"]==r]
    for audit in review["cases"]:
        key=(audit["fee_basis_points"],audit["rule"])
        computed=keyed[key]
        rows=subset(*key)
        m=computed["thirty_years"]
        cp=audit["compound"]
        for k,v in audit["one_year"].items():
            match(v,computed["one_year"][k])
        for k in ("starts","terminal_minimum","terminal_maximum","terminal_median"):
            match(cp[k],m[k])
        if cp["worst_drawdown_start"] != m["worst_drawdown_start"]:
            timeline=readj("Ties.json")
            verify({"ties.py":timeline["script_sha256"]})
            event,=[e for e in timeline["cases"] if (e["bps"],e["rule"])==key]
            names={e["start"] for e in event["paths"]}
            assert names=={cp["worst_drawdown_start"],m["worst_drawdown_start"]}
            assert len({e["peak"] for e in event["paths"]})==1
            assert len({e["trough"] for e in event["paths"]})==1
            assert all(e["drawdown"]==m["worst_drawdown"] for e in event["paths"])
            tied.append(event)
        else:
            match(cp["worst_drawdown_start"],m["worst_drawdown_start"])
        for k in ("worst_drawdown","median_drawdown"):
            match(cp[k+"_fraction"],-m[k])
        for k,l in (("triggered","hit_rolling"),("trigger_by_300","trigger_by_month_300"),
                    ("median_month_among_triggers","median_time_first_rolling")):
            match(cp[k],m[l])
        for y,(v,t) in cp["by_start"].items():
            item,=[r for r in rows if r["start"]==y]
            match(v,float(item["ending"]))
            match(t,int(item["first_48k"]) if item["first_48k"] else None)
        trig=audit["triggered_pay"]
        for k,l in (("starts","hit_rolling"),("median_payments","median_payouts_after_trigger"),
                    ("retained_trigger_balance","trigger_retained_to_end")):
            match(trig[k],m[l])
        for h in (12,60,120):
            match(trig["immediate_"+str(h)],sum(int(r["trigger_immediate"])>=h for r in rows))
            match(trig["ever_"+str(h)],sum(int(r["trigger_longest"])>=h for r in rows))
        all_paid=[p for p in rows if int(p["trigger_eligible"])>=60 and p["trigger_count"]==p["trigger_eligible"]]
        match(trig["met_all_with_60_observable_and_principal"],sum(r["trigger_retained_40k"]=="True" for r in all_paid))
        match(trig["paid_every_month_with_60_observable_and_kept_trigger"],sum(r["trigger_retained"]=="True" for r in all_paid))
        fixed=audit["wait_240"]
        for k,l in (("starts","starts"),("median_payments","fixed_median_payments"),("full_120","fixed_120"),
                    ("full_120_and_principal","fixed_120_and_40k"),("full_120_and_retained","fixed_120_retained"),
                    ("indexed_full_120","indexed_120"),("indexed_full_120_and_retained","indexed_120_retained"),
                    ("median_terminal","fixed_median_terminal")):
            match(fixed[k],m[l])
    for r in review["joint"]:
        p,=[p for p in s["matched"] if p["cost_bps"]==r["fee_basis_points"] and p["compared_with"]=="equal"]
        match(p["adaptive_higher_terminal"],r["adaptive_higher"])
        match(p["adaptive_smaller_drawdown"],r["adaptive_shallower"])
    original=count
    for r in five["cases"]:
        m=keyed[r["fee_basis_points"],r["rule"]]["thirty_years"]
        for k,l in (("all_sixty","immediate_60"),("saved_balance_maintained","immediate_60_retained"),
                    ("observable","trigger_by_month_300"),("median_investment_gain","median_earnings_during_60_success")):
            match(r[k],m[l])
        match(r["median_balance_change"],round(m["median_earnings_during_60_success"]-240000,2))
    # Within-sheet identities use the one-cent tolerance for displayed, rounded amounts.
    for p in starts:
        assert int(p["fixed_count"])*4000==float(p["fixed_paid"])
        assert int(p["trigger_count"])*4000==float(p["trigger_paid"])
        for prefix in ("fixed_","indexed_","trigger_"):
            val=float(p[prefix+"paid"])+float(p[prefix+"terminal"])-40000
            assert abs(val-float(p[prefix+"total_gain"]))<.011
        assert math.isclose(float(p["ending"])-40000,float(p["profit"]),abs_tol=.011)
    for p in readc("RecentMonths.csv"):
        assert abs(float(p["closing"])-float(p["opening"])-float(p["gain"]))<.011
    after_five=count
    e=readj("exposure/Results.json")
    x=readj("independent/Exposure.json")
    verify(x["hashes"],ROOT/"independent")
    for r in e["cases"]:
        group=x["cases"][str(r["bps"])]
        old=group[r["strategy"]]
        pair=group["adaptive_vs_"+r["strategy"]]
        for k,l in (("starts","starts"),("median_terminal","median_terminal"),("all_payments","all_120"),
                    ("kept_wait_wealth","retained_120")):
            match(old[k],r[l])
        for k in ("median_drawdown","worst_drawdown"):
            match(old[k+"_fraction"],-r[k])
        for k,l in (("higher_terminal","active_higher"),("shallower_drawdown","active_shallower"),
                    ("more_months_paid","active_more_paid")):
            match(pair[k],r[l])
    for r in e["same_vs_constant"]:
        pair=x["cases"][str(r["bps"])]["same_vs_constant"]
        for k,l in (("higher_terminal","same_higher"),("shallower_drawdown","same_shallower"),
                    ("more_months_paid","same_more_paid")):
            match(pair[k],r[l])
    seal=readj("exposure/Protocol.json")
    verify({"exposure/Plan.md":seal["plan_sha256"],"Summary.json":seal["initial_summary_sha256"],
            "exposure/study_exposure.py":e["code_sha256"],"exposure/Cases.csv":e["cases_sha256"]})
    assert not s["comparison_pass"] and e["selection_advantage"]
    result=dict(main_agreements=original,five_year_agreements=after_five-original,
                exposure_agreements=count-after_five,total_exact=count,
                differing_start_label_on_identical_drawdown=tied,
                rule_cost_cases=9,original_starts=621,short_start_rows=882,exposure_rows=len(readc("exposure/Cases.csv")),
                files={k:fingerprint(ROOT/k) for k in ("Evidence.json","independent/Rebuilt.json","independent/FiveYears.json",
                       "exposure/Results.json","independent/Exposure.json","Ties.json","check.py","check_first.py")})
    return result

if __name__=="__main__":
    assert sys.version_info[:2]==(3,12)
    out=reconcile()
    target=ROOT/"Agreement.json"
    if target.exists():
        assert readj("Agreement.json")==out
    else:
        target.write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(out,indent=2))
