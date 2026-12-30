"""Compare the independent exact R2 returns and sales against all five lead outputs."""
import csv
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json

from r2_rebuild import HERE, ROOT, P, run, shift, end, period, data, chart_range


def verify():
    result = run()
    _,levels = data()
    counts = Counter()
    failures = []
    hashes = {}
    def read(name):
        p = ROOT/name
        hashes[name] = sha256(p.read_bytes()).hexdigest()
        with p.open(encoding="utf-8-sig",newline="") as f:
            return json.load(f) if name.endswith(".json") else list(csv.DictReader(f))
    def check(section,k,x,y,digits=None):
        counts[section] += 1
        if x is None:
            valid = y is None or y==""
        elif digits is not None:
            valid = abs(F(str(y))-x) <= F(1,2*10**digits)
        elif type(x) in (int,bool):
            valid = str(x)==str(y)
        else:
            valid = x==y
        if not valid:
            failures.append([section,k,str(x),str(y)])
    def fields(section,key,expected,external,precision=None):
        precision = precision or {}
        for name,value in expected.items():
            check(section,key+" "+name,value,external[name],precision.get(name))

    summary = read("Robustness.json")
    fields("release","",dict(authorization=False,decision_authority=False,
        alternative_observations=True,missing_earlier_nport=[]),summary)
    for name,h in summary["input_sha256"].items():
        check("inputs",name,sha256((ROOT/name).read_bytes()).hexdigest(),h)
    reports = {}
    for name in ["cash/MstyAlternative.csv","filings/NvdyAlternative.csv","control/YmaxAlternative.csv"]:
        for r in read(name):
            reports[r["ticker"],r["date"][:7]]=r["source"]
    expected_gaps = {}
    for label,v in result["changes"].items():
        s,m=label.split()
        lower,_,upper=chart_range(levels,s,m)
        expected_gaps[s,m] = dict(ticker=s,month=m,illustration_pct=v["chart"],nport_pct=v["nport"],
            source=reports[s,m],nport_minus_chart_pp=v["diff_points"],
            illustration_low_pct=(lower-1)*100,illustration_high_pct=(upper-1)*100,
            rounding_overlaps=v["rounding_overlap"])
    gaps = read("ReturnDifferences.csv")
    prec = {k:8 for k in ("illustration_pct","nport_pct","nport_minus_chart_pp",
                          "illustration_low_pct","illustration_high_pct")}
    check("monthly pairs","count",len(expected_gaps),len(gaps))
    check("monthly pairs","keys",set(expected_gaps),{(v["ticker"],v["month"]) for v in gaps})
    for row in gaps:
        key = row["ticker"],row["month"]
        fields("monthly pairs"," ".join(key),expected_gaps[key],row,prec)
    worst = max(expected_gaps.values(),key=lambda x:abs(x["nport_minus_chart_pp"]))
    fields("monthly summary","maximum",worst,summary["paired"]["worst_by_pp"],prec)
    fields("monthly summary","all",dict(original_rows=48,paired=len(expected_gaps),
        beyond_rounding=sum(not x["rounding_overlaps"] for x in expected_gaps.values())),summary["paired"])
    for filename,rows in [("AlternativeYears.csv",read("AlternativeYears.csv")),("published_periods",summary["published_periods"])]:
        keys = [f'{v["ticker"]} {v["entry"][:7]} {v["months"]}' for v in rows]
        check(filename,"keys",sorted(result["periods"]),sorted(keys))
        for key,other in zip(keys,rows):
            x = result["periods"][key]
            expected = dict(ticker=x["ticker"],entry=x["entry"],end=end(shift(x["entry"],x["months"])),
                months=x["months"],printed_pct=x["printed"],original_path_pct=x["chart0"],nport_pct=x["nport0"],
                nport_low_pct=x["nport-1"],nport_high_pct=x["nport1"],
                nport_rounding_matches_printed=x["nport_overlap"],missing_nport=0)
            fields(filename,key,expected,other,{k:8 for k in expected if k.endswith("_pct")})
    mapping = {"chart_then_nport":"annual","nport":"NPORT","favorable_union":"wide"}
    fee = {"free":0,"base":10,"higher":50}
    money = {k:2 for k in ["paid","remaining","low","no_sales","whole_cent_limit"]}
    def core(x,n):
        return dict(full=x["full"],paid=x["paid"],remaining=x["final"],low=x["low"],
            low_month=x["low_month"],first_below=x["first_breach"],first_short=x["first_gap"],
            principal_and_all_checks=(x["full"]==n and x["low"]>=P),
            end_and_all_checks=(x["full"]==n and x["final"]>=P))
    timeline = {}
    for series,case in mapping.items():
        y = summary["hindsight"][series]
        check("hindsight",series+" missing",None,y["missing"])
        check("hindsight",series+" horizons",["12","16"],sorted(y["checkpoints"]))
        for n in (12,16):
            v = result["switches"][f"{case} {n}"]
            row = y["checkpoints"][str(n)]
            k = f"{case} {n}"
            fields("hindsight",k,core(v,n)|dict(no_sales=v["no_draw"],whole_cent_limit=v["ceiling_cents"],
                limiting_month=v["flat_month"]),row,money)
            check("hindsight",k+" exact",v["exact_ceiling"],row["level_limit"]["fraction"])
            check("hindsight",k+" rounded",v["flat_ceiling"],row["level_limit"]["rounded"],10)
            if n == 16:
                timeline[series,"hindsight",0,0] = v["rows"]
        for tag,bps in fee.items():
            for guard in (0,40000):
                key=f"{series}_{tag}_{guard}"
                y=summary["fund_sales"][key]
                check("sales",key+" missing",None,y["missing"])
                check("sales",key+" horizons",["12","16","24"],sorted(y["checkpoints"]))
                for n in (12,16,24):
                    v = result["sales"][f"{case} 2023-10 {n} {bps} {int(bool(guard))}"]
                    fields("sales",f"{key} {n}",core(v,n)|dict(no_sales=v["no_draw"]),y["checkpoints"][str(n)],money)
                    if n == 24:
                        timeline[series,"NVDY",bps,guard] = v["rows"]
    check("sales","groups",18,len(summary["fund_sales"]))
    paths = read("AlternativeTiming.csv")
    check("monthly paths","rows",sum(map(len,timeline.values())),len(paths))
    for (series,case,bps,guard),mine in timeline.items():
        other = [v for v in paths if (v["series"],v["case"],int(v["cost_bps"]),int(v["guard"]))==
                 (series,case,bps,guard)]
        label = f"{series} {case} {bps} {guard}"
        check("monthly paths",label+" length",len(mine),len(other))
        for x,y in zip(mine,other,strict=True):
            expected = dict(entry="2024-12-31" if case=="hindsight" else "2023-10-31",months=len(mine),
                month=x["month"],selected=x.get("winner","NVDY"),return_pct=x["return_pct"],
                untouched=x["untouched"],before=x["before"],draw=x["paid"],net_remaining=x["after"],
                max_level_this_close=x["flat_maximum"])
            fields("monthly paths",label+" "+x["month"],expected,y,
                dict(return_pct=8,untouched=2,before=2,draw=2,net_remaining=2,max_level_this_close=8))
    entries = read("AlternativeStarts.csv")
    check("starts","total",66,len(entries))
    check("starts","summaries",6,len(summary["overlapping_windows"]))
    for series,case in mapping.items():
        for n in (12,16):
            group = [r for r in entries if int(r["months"])==n and r["series"]==series]
            dates = [end(shift("2023-10",i)) for i in range(25-n)]
            key=f"{series} {n}"
            check("starts",key+" dates",dates,[r["entry"] for r in group])
            tails = []
            for d,y in zip(dates,group,strict=True):
                x = result["starts"][f"{case} {d[:7]} {n}"]
                v=core(x,n)
                tails.append(v)
                fields("starts",key+" "+d,v|{"missing":None},y,money)
            other, = [r for r in summary["overlapping_windows"] if r["series"]==series and r["months"]==n]
            fields("window totals",key,dict(windows=len(dates),verified=len(tails),
                all_checks=sum(x["full"]==n for x in tails),
                terminal_pass=sum(x["end_and_all_checks"] for x in tails),
                strict_pass=sum(x["principal_and_all_checks"] for x in tails)),other)
    payload = dict(count=sum(counts.values()),categories=counts,hashes=hashes,discrepancies=failures)
    (HERE/"R2Comparison.json").write_text(json.dumps(payload,indent=2)+"\n",encoding="utf-8")
    print(sum(counts.values()),"comparisons.",len(failures),"discrepancies.",failures[:4])
    assert not failures


if __name__=="__main__":
    verify()
