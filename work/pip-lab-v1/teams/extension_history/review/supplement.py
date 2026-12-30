"""Supplementary post-replay checks on study labels and aggregation, using the sealed independent paths."""
from collections import Counter
from datetime import UTC,datetime
from itertools import groupby
import json
from pathlib import Path
from reproduce import Market,epoch,START,COSTS,sha,certify,persist,HERE,ym
from reconcile import csvrows,REPORTS,RAW,ours,theirs

PIN="185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355"
stats=Counter()
issues=[]


def check(name,identifier,expected,seen):
    for key,v in expected.items():
        stats[name+"_checks"]+=1
        actual=seen.get(key,"UNAVAILABLE_COLUMN")
        if isinstance(v,float) and actual not in ("","UNAVAILABLE_COLUMN") and abs(float(actual)-v)<=.000000501:continue
        if actual!=("" if v is None else str(v)):
            stats[name+"_fail"]+=1
            if len(issues)<12:issues.append(dict(kind=name,path=identifier,field=key,expected=v,seen=actual))
    stats[name+"_rows"]+=1


def iso(t):
    return datetime.fromtimestamp(int(t),UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def subset(name,v):
    if name=="all":return True
    if name=="strict":return v["strict"]
    if name=="outside-strict":return not v["strict"]
    if name.startswith("year-"):return name[5:]==v["month"][:4]
    if name.startswith("phase-"):
        return (name[6]=="1")== (v["month"]<"2022-02") and (not name.endswith("strict") or v["strict"])
    raise ValueError(name)


def monthly(pop):
    def average(v):
        return sum(v)/len(v) if v else None
    done=[m for m in pop if m["renew"] is not None]
    viable=[m for m in done if m["new"]["sales"]]
    fixed=[m for m in pop if m["fixed"] is not None]
    active=sum(v["renew"]>0 for v in done)
    winner=max([m for m in done if m["renew"]>0],key=lambda m:m["renew"],default=None)
    other=[m for m in done if m is not winner]
    summary=dict(total=len(pop),resolved=len(done),unresolved=len(pop)-len(done),
            idle=len(done)-len(viable),active=len(viable),no_signal=0,missed_only=0,
            no_quorum=sum(m["new"]["no_quorum"]==m["new"]["reviews"] for m in done),positive=active,
            sales_before_gaps=sum(m["new"]["sales"] for m in pop if m["renew"] is None),
            sales_resolved=sum(m["new"]["sales"] for m in done),resolved_fixed=len(fixed),
            fixed_sales_resolved=sum(m["old"]["sales"] for m in fixed),fixed_idle=sum(not m["old"]["sales"] for m in fixed),
            continued_positions=sum(m["new"]["extended_sales"] for m in done),
            extensions=sum(m["new"]["extensions"] for m in done),
            mean_renew=average([m["renew"] for m in done]),mean_fixed=average([m["fixed"] for m in fixed]),
            mean_renew_active=average([m["renew"] for m in viable]),
            strongest_month=winner["month"] if winner else "",strongest_net=winner["renew"] if winner else None,
            remaining_months=len(other),remaining_renew_mean=average([m["renew"] for m in other]))
    for k in ["fixed","btc","first"]:
        common=[m for m in done if m[k] is not None]
        rest=[m for m in common if m is not winner]
        diffs=[m["renew"]-m[k] for m in common]
        pairs=dict(pairs=len(common),beat=sum(d>0 for d in diffs),tie=diffs.count(0),
                   renew_mean=average([m["renew"] for m in common]),comparison_mean=average([m[k] for m in common]),
                   difference=average(diffs),remaining_pairs=len(rest),
                   remaining_difference=average([m["renew"]-m[k] for m in rest]))
        summary.update({k+"_"+field:n for field,n in pairs.items()})
        if k=="fixed":
            summary.update(paired_sales_renew=sum(m["new"]["sales"] for m in common),
                    paired_sales_fixed=sum(m["old"]["sales"] for m in common),
                    paired_friction_saved_mean=average([m["old"]["friction"]-m["new"]["friction"] for m in common]),
                    paired_gross_change_mean=average([m["new"]["raw"]-m["old"]["raw"] for m in common]))
    return summary


def evaluate(rows):
    def above(x,y=0):
        return None if x is None or y is None else x>y
    rs=rows["renew","standard",""]
    r=rs["summary"]
    f=rows["fixed","standard",""]["summary"]
    n=r["net"]
    common=f["net"] is not None and n is not None
    exclusions=[row["summary"]["net"] for (rule,cost,s),row in rows.items() if s and cost=="standard"]
    worst=min(exclusions) if None not in exclusions else None
    stress=rows["renew","stress",""]["summary"]["net"]
    sale15=rows["renew","sale15",""]["summary"]["net"]
    result=dict(start=rs["start"],end=rs["end"],strict_legacy=rs["prior_coverage"],net=n,sales=r["sales"],
                extensions=r["extensions"],extended_sales=r["extended_sales"],fixed_net=f["net"],fixed_sales=f["sales"],
                hold_btc=rs["btc"]["net"],first_hold=rs["first"]["net"],stress_net=stress,sale15_net=sale15,
                net_difference=n-f["net"] if common else None,gross_change=r["raw"]-f["raw"] if common else None,
                friction_saved=f["friction"]-r["friction"] if common else None,extension_delta=r["extension_delta"],
                remainder=n-f["net"]-r["extension_delta"] if common else None,worst_exclusion=worst,
                positive_exclusions=sum(above(x) is True for x in exclusions),unpriced_exclusions=exclusions.count(None))
    tests=dict(any_extension=bool(r["extensions"]),at_least_100=r["sales"]>=100,
               fewer_sales=f["sales"]>r["sales"] if common else None,
               lower_friction=f["friction"]>r["friction"] if common else None,beat_cash=above(n),
               beat_fixed=above(n,f["net"]),beat_btc=above(n,rs["btc"]["net"]),beat_first=above(n,rs["first"]["net"]),
               stress_positive=above(stress),sale15_positive=above(sale15),drop_best_sale=above(r["without_sale"]),
               drop_best_month=above(r["without_month"]),drop_best_asset=above(r["without_asset"]),exclusions_positive=above(worst))
    result.update(tests,passes=all(tests.values()),failures="|".join(k for k,v in tests.items() if v is False),
                  undefined="|".join(k for k,v in tests.items() if v is None))
    return result


def verify():
    receipt=REPORTS/"Receipt.json"
    certify(sha(receipt)==PIN,"receipt")
    config=json.loads(receipt.read_bytes())["sealed"]
    for name,f in config["files"].items():
        certify(sha(REPORTS/(name+".csv"))==f["sha256"],"pin",name)
        certify(sum(1 for _ in csvrows(name+".csv"))==f["rows"],"length",name)
    certify(sha(RAW)==json.loads((HERE/"Replay-receipt.json").read_bytes())["sha256"],"replay")
    cases={theirs(r):r for r in csvrows("cases.csv")}
    gaps={theirs(r):r for r in csvrows("gaps.csv")}
    annual={theirs(r)+(r["year"],):r for r in csvrows("annual.csv")}
    crossing={theirs(r)+(int(r["entry"]),):r for r in csvrows("cross_year.csv")}
    checks={(r["group"],r["window"]):r for r in csvrows("comparisons.csv")}
    snapshots={(r["group"],r["window"]):r for r in csvrows("windows.csv")}
    summary={}
    g0=""
    with RAW.open("rb") as f:
        for (group,w),collection in groupby((json.loads(line) for line in f),lambda r:ours(r)[:2]):
            if group!=g0:
                m=Market("A" if group=="earlier" else "B")
                g0=group
            book={ours(r)[2:]:r for r in collection}
            v=book["renew","standard",""]
            a,b=m.index(v["start"]),m.index(v["end"])
            labels=dict(start=v["start"],end=v["end"],strict_legacy=v["prior_coverage"],
                   planned_reviews=(b-a)//6,four_histories=sum(m.leader(i,"")[0]>=4 for i in range(a,b,6)),
                   leader_reviews=sum(m.leader(i,"")[1] is not None for i in range(a,b,6)),
                   absent_asset_hours=sum(m.open[s][a:b].count(0.) for s in m.symbols),
                   missing_btc_hours=m.open["BTCUSDT"][a:b].count(0.))
            check("window",(group,w),labels,snapshots.pop((group,w)))
            check("criteria",(group,w),evaluate(book),checks.pop((group,w)))
            if v["period"]=="month":
                for cost in COSTS:
                    data=book["renew",cost,""]
                    old=book["fixed",cost,""]["summary"]
                    new=data["summary"]
                    summary.setdefault((group,cost),[]).append(dict(month=v["start"],strict=v["prior_coverage"],
                        renew=new["net"],fixed=old["net"],btc=data["btc"]["net"],first=data["first"]["net"],old=old,new=new))
            for key3,row in book.items():
                key=(group,w)+key3
                new=row["summary"]
                missing=new["unpriced_at"]
                entry=new["open_entry"]
                status="missing_held" if missing is not None else ("priced" if new["sales"] else "no_quorum")
                if missing and missing==entry+(1+new["open_extensions"])*96*3600:status="missing_exit"
                open_cross=int(bool(missing and ym(missing)[:4]!=ym(entry)[:4]))
                trades=row["trades"]
                crosses=[r for r in trades if ym(r["entry"])[:4]!=ym(r["exit"])[:4]]
                updates=dict(status=status,strict_legacy=v["prior_coverage"],open_crossed_year=open_cross,
                        open_fee=COSTS[key3[1]][1] if missing else 0,cross_year_sales=len(crosses),
                        remaining_reviews=(b-a)//6-new["reviews"],last_settled_cash=START+new["closed_net"],
                        continued_positions=new["extended_sales"]+int(bool(new["open_extensions"])),
                        unpriced_utc=iso(missing),open_utc=iso(entry),close_100_utc=iso(new["close_100"]))
                check("case_label",key,updates,cases.pop(key))
                for t in crosses:
                    check("cross",key,dict(**t,entry_utc=iso(t["entry"]),exit_utc=iso(t["exit"])),crossing.pop(key+(t["entry"],)))
                if missing:
                    verify_gap={**new,**updates}
                    source=gaps.pop(key)
                    check("gap",key,{k:verify_gap[k] for k in source if k in verify_gap},source)
                if row["period"]=="month" or key3[2]:continue
                for year in range(int(v["start"][:4]),1+int(v["end"][:4])):
                    start=max(v["start"],str(year)+"-01")
                    end=min(v["end"],str(year+1)+"-01")
                    if end<=start:continue
                    x,y=epoch(start),epoch(end)
                    state="after_gap" if missing and missing<x else "halted" if missing and missing<y else "settlement_year"
                    closed=[r for r in trades if x<=r["exit"]<y]
                    boundaries=[(r["entry"],r["exit"]) for r in trades]
                    if missing:boundaries.append((entry,missing))
                    annual_labels=dict(start=start,end=end,status=state,sales=None if state=="after_gap" else len(closed),
                        closed_net=None if state=="after_gap" else sum(r["net"] for r in closed),
                        enters_with_position=None if state=="after_gap" else int(any(p<x<=q for p,q in boundaries)),
                        carries_out=None if state!="settlement_year" else int(any(p<y<=q for p,q in boundaries)))
                    check("year",key+(year,),annual_labels,annual.pop(key+(str(year),)))
    certify(not any((cases,gaps,annual,crossing,checks,snapshots)),"extra rows")
    for r in csvrows("monthly.csv"):
        subsetkey=r["subset"]
        key=r["group"],r["scenario"]
        sample=[item for item in summary[key] if subset(subsetkey,item)]
        check("month",key+(subsetkey,),monthly(sample),r)
    for name,fields in (("trades",{"entry_utc":"entry","exit_utc":"exit"}),
                        ("renewals",{"review_utc":"decision"}),("passive",{"entry_utc":"entry","exit_utc":"exit","gap_utc":"first_gap"})):
        for r in csvrows(name+".csv"):
            check(name+"_utc",r["window"],{k:iso(r[col]) for k,col in fields.items()},r)
    data=dict(role="Post-replay label and receipt checks",receipt=PIN,code=sha(Path(__file__).resolve()),counts=dict(stats),issues=issues)
    print(json.dumps(data,indent=2))
    if not issues:persist(HERE/"Supplement.json",data)
    certify(not issues,"inspect differences")


if __name__=="__main__":verify()
