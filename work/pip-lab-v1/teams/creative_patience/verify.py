"""PIP-178. Cross-check time, cost and shared evidence from independent owners."""
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from datetime import UTC, datetime
from hashlib import sha256

ROOT=Path(__file__).resolve().parent
KEY=("window","cost","mode","basket")
FIXED="BNB+BTC+ETH"
ALIASES={"close_lot_days":"closing_lot_days","worse_opens":"worse_gaps","best":"best_gain",
         "repeat_sales":"repeated","without_best_year":"without_calendar_high","missing_exits":"unpriced_exits"}


def rows(name):
    with (ROOT/name).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def read(name):
    return json.loads((ROOT/name).read_bytes())


def index(records,parts):
    result={tuple(r[k] for k in parts):r for r in records}
    assert len(result)==len(records)
    return result


def compare(ours,other,parts=KEY,aliases=None):
    left,right=index(ours,parts),index(rows(other),parts)
    assert left.keys()==right.keys(),other
    for k,r in right.items():
        for col,value in r.items():
            same=(aliases or {}).get(col,col)
            actual=str(left[k][same])
            assert actual==value,(other,k,col,actual,value)
    return dict(source=other,rows=len(right),fields=len(right)*len(r),columns=list(r))


def verify():
    accounts=rows("Accounts.csv")
    sales=rows("Sales.csv")
    # The independent owner always removes the best calendar year, even if all lost.
    # Kept separately from the original PIP-173 convention of removing positive years only.
    annual=defaultdict(Counter)
    for r in sales:
        annual[tuple(r[k] for k in KEY)][r["exit"][:4]]+=int(r["net"])
    for r in accounts:
        key=tuple(r[k] for k in KEY)
        cal=range(2020,2024) if r["window"]=="early" else range(2024,2027)
        r["without_calendar_high"]=int(r["net"])-max(annual[key][str(y)] for y in cal)
    screened=rows("Screen.csv")
    for r in screened:
        assert int(r["net"])==int(r["sales"])==0
        r["without_calendar_high"]=0
    primary_sales=[dict(**r,repeat=int(r["purchase"]!="1")) for r in sales if r["basket"]==FIXED]
    checks=[compare(accounts,"reproduction/Accounts.csv",aliases=ALIASES),
            compare(screened,"reproduction/Minimum.csv",aliases=ALIASES),
            compare(rows("Daily.csv"),"reproduction/Daily.csv",KEY+("date",),{"exposed":"before_low"}),
            compare(primary_sales,"reproduction/Sales.csv",KEY+("sequence",)),
            compare(rows("Years.csv"),"reproduction/Years.csv",KEY+("year",)),
            compare(rows("Omissions.csv"),"reproduction/Omissions.csv",KEY[:3]),
            compare(sales,"timing/Events.csv",KEY+("sequence",))]
    result=read("Overview.json")
    repeated=read("reproduction/Summary.json")
    assert repeated["all_four_cases"]==result["across_all_four"]
    groups=index(rows("Selection.csv"),("window","cost","mode","common_names"))
    gates=index(result["primary_checks"],("window","cost"))
    for r in repeated["cases"]:
        w,c=r["window"],r["cost"]
        row=groups[w,c,"Wait","all"]
        assert r["median"]==float(row["median_final"])
        for level,data in r["neighbors"].items():
            g=groups[w,c,"Wait",level]
            assert (data["total"],data["ahead"],data["tied"])==tuple(int(g[k]) for k in ("portfolios","above_fixed","equal_fixed"))
        assert all(gates[w,c][k]==v for k,v in r["fixed_tests"].items())
    parts=defaultdict(Counter)
    years=defaultdict(Counter)
    for r in sales:
        key=tuple(r[c] for c in KEY)
        parts[key][r["ticker"]]+=int(r["net"])
        years[key][r["exit"][:4]]+=int(r["net"])
    event_types=len({tuple(r[c] for c in ("ticker","entry","exit","reason")) for r in sales})
    by_name=index(rows("timing/Cases.csv"),KEY)
    by_year=index(rows("critic/YearCheck.csv"),KEY)
    omitted=[]
    year_diff,sale_diff,name_diff=0,0,0
    for k,r in index(accounts,KEY).items():
        n=int(r["net"])
        calrange=range(2020,2024) if k[0]=="early" else range(2024,2027)
        best_calendar=max(years[k][str(y)] for y in calrange)
        best_settled=max(years[k].values())
        best_name=max(parts[k].values())
        y=by_year[k]
        assert n-max(0,best_calendar)==int(y["published_without_positive_year"])==int(r["without_year"])
        assert n-best_calendar==int(y["without_highest_calendar_year"])
        assert n-best_settled==int(y["without_highest_year_with_sales"])
        a=by_name[k]
        assert n-max(0,best_name)==int(r["without_top_name"])
        assert n-best_name==int(a["weakest_deletion"])
        year_diff+=best_calendar<0
        sale_diff+=best_settled<0
        name_diff+=best_name<0
        for t in k[-1].split("+"):
            assert int(a[t])==parts[k][t]
            omitted.append(dict(**dict(zip(KEY,k)),ticker=t,contribution=parts[k][t],net_without_ticker=n-parts[k][t]))
    assert len(omitted)==7920
    timeline=read("critic/Challenge.json")
    membership=read("timing/Comparison.json")
    assert timeline["annual"]["calendar_diff"]["total"]==year_diff
    assert timeline["annual"]["selling_diff"]["total"]==sale_diff
    assert membership["deletion_convention"]["rows_with_all_negative_names"]==name_diff
    basket_rows=rows("Paired.csv")
    passing={}
    for test in ("cash_passed","without_best_passed"):
        winners=[set(b.split("+")) for b in {p["basket"] for p in basket_rows}
                 if all(int(p[test]) for p in basket_rows if p["basket"]==b)]
        overlaps=[bool(s&t) for s,t in combinations(winners,2)]
        passing[test]=dict(count=len(winners),pairs=len(overlaps),shared=sum(overlaps))
        original=membership["overlap"]["Wait"]["positive" if test=="cash_passed" else "without_best"]
        assert (len(winners),len(overlaps),sum(overlaps))==(original["baskets"],original["pairs"],original["shared_pairs"])
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,list(omitted[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(omitted)
    proof=dict(task="PIP-178",data_checks=checks,fields=sum(r["fields"] for r in checks),
               prior_hold=result["prior_hold_checks"],calendar_year_difference=year_diff,
               year_with_sales_difference=sale_diff,highest_name_difference=name_diff,
               shared_pairs=passing,unique_sale_events=event_types,all_exclusions=len(omitted))
    files=["Freeze.json","Methods.json","replay.py","analyze.py","verify.py","verify_original.py","FirstCheck.md","Overview.json","Accounts.csv",
           "Daily.csv","Assets.csv","Years.csv","Omissions.csv","Sales.csv","Selection.csv","Denied.csv",
           "Paired.csv","Orders.csv","Screen.csv","ScreenOrders.csv","Contribution.csv",
           "reproduction/Receipt.json","timing/Comparison.json","timing/Receipt.json",
           "critic/YearCheck.csv","critic/Challenge.json"]
    proof["sha256"]={s:sha256((ROOT/s).read_bytes()).hexdigest() for s in files}
    data=buf.getvalue().encode()
    proof["sha256"]["AllOmissions.csv"]=sha256(data).hexdigest()
    return proof,data


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1] not in ("build","check"):
        raise ValueError("Use Python 3.12 -B and build or check")
    result,data=verify()
    result["utc"]=datetime.now(UTC).isoformat() if sys.argv[1]=="build" else read("Verification.json")["utc"]
    for filename,raw in [("AllOmissions.csv",data),("Verification.json",(json.dumps(result,indent=2,sort_keys=True)+"\n").encode())]:
        if sys.argv[1]=="build":
            with (ROOT/filename).open("xb") as f:
                f.write(raw)
        assert (ROOT/filename).read_bytes()==raw
    print("Matched",result["fields"],"fields and",len(result["data_checks"]),"independent tables")
