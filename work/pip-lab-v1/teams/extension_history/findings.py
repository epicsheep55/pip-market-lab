"""Post-run report arithmetic. It only reads frozen evidence and never calculates signals."""
import csv
from collections import Counter
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from seal import HERE,OUT,canonical,check,digest,read,sealed

PROOF="185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355"
D=Decimal
UNIT=D(1000000)
def as_dollars(value,n=1):
    return str((D(value)/n/UNIT).quantize(D(".000001"),rounding=ROUND_HALF_UP))


def rows(name):
    with (OUT/(name+".csv")).open("r",encoding="ascii",newline="") as f:yield from csv.DictReader(f)


def subset(group,strict):
    paths=[z for z in rows("cases") if z["group"]==group and z["window"].startswith("month-") and
           z["scenario"]=="standard" and not z["omitted"] and (not strict or z["strict_legacy"]=="True")]
    by_key={(r["window"],r["rule"]):r for r in paths}
    priced={t:r for (t,rule),r in by_key.items() if rule=="renew" and r["net"]!=""}
    fixed={t:r for (t,rule),r in by_key.items() if rule=="fixed" and r["net"]!=""}
    check(set(priced)==set(fixed),"paired statuses")
    n=len(priced)
    mi=lambda s:sum(int(v[s]) for v in priced.values())
    fi=lambda s:sum(int(v[s]) for v in fixed.values())
    counted=next(r for r in rows("monthly") if r["group"]==group and r["subset"]==("strict" if strict else "all") and r["scenario"]=="standard")
    check(n==int(counted["resolved"])==int(counted["fixed_pairs"]),"pair count")
    check(abs(mi("net")/n-float(counted["mean_renew"]))<1e-6,"panel")
    check(mi("net")-fi("net")==mi("raw")-fi("raw")+fi("friction")-mi("friction"),"decomposition")
    amounts=Counter()
    best=None
    for t in rows("trades"):
        if (t["group"]!=group or t["window"] not in priced or t["scenario"]!="standard" or
            t["omitted"] or t["rule"]!="renew"):continue
        amounts[t["window"]]+=int(t["net"])
        if not best or int(t["net"])>int(best["net"]):best=t
    check(all(amounts[k]==int(v["net"]) for k,v in priced.items()),"monthly cash identity")
    check(best["window"][6:]==counted["strongest_month"] and int(best["net"])>0,"best timing")
    m=best["window"]
    check(best["net"]==priced[m]["sale_amount"] and int(best["net"])==max(int(r["sale_amount"]) for r in priced.values()),"best positive sale")
    check(int(priced[m]["net"])-int(best["net"])==int(priced[m]["without_sale"]),"removal")
    return dict(basket=group,cohort="strict" if strict else "all",resolved_months=n,unresolved_months=len(by_key)//2-n,
                idle=sum(int(r["sales"])==0 for r in priced.values()),
                sales=mi("sales"),fixed_sales=fi("sales"),renewals=mi("extensions"),
                continued_positions=mi("extended_sales"),better_than_first_expiry=mi("extended_better"),
                original_mean=as_dollars(mi("net"),n),fixed_mean=as_dollars(fi("net"),n),
                gross_change_mean=as_dollars(mi("raw")-fi("raw"),n),friction_saved_mean=as_dollars(fi("friction")-mi("friction"),n),
                difference_vs_fixed_mean=as_dollars(mi("net")-fi("net"),n),
                extension_delta_mean=as_dollars(mi("extension_delta"),n),
                remaining_delta_mean=as_dollars(mi("net")-fi("net")-mi("extension_delta"),n),
                strongest_month=m[6:],strongest_month_net=as_dollars(priced[m]["net"]),
                best_sale_symbol=best["symbol"],best_sale_at=best["exit_utc"],best_sale=as_dollars(best["net"]),
                strongest_month_without_best_sale=as_dollars(priced[m]["without_sale"]),
                fixed_denominator_mean_without_one_best_sale=as_dollars(mi("net")-int(best["net"]),n),
                mean_excluding_strongest_month=as_dollars(mi("net")-int(priced[m]["net"]),n-1),
                mean_excluding_each_months_best_positive_sale=as_dollars(mi("without_sale"),n))


def main():
    check(digest(OUT/"Receipt.json")==PROOF,"scoring receipt")
    receipt=read(OUT/"Receipt.json")
    check(sealed()==receipt["sealed"]["source_seal"],"code proof")
    match=read(HERE/"review"/"Match.json")
    check(match["pass_all"] and not match["differences"],"independent reproduction")
    for name,metadata in receipt["sealed"]["files"].items():
        file=name+".csv"
        check(metadata["sha256"]==digest(OUT/file) and metadata["rows"]==sum(1 for _ in rows(name)),"output",file)
        if name in ("cases","trades","renewals","passive"):
            check(metadata["sha256"]==match["lead_hashes"][file],"review mismatch",file)
    check(read(HERE/"Design.json")["utc"]<read(HERE/"Code.json")["utc"]<receipt["started"]<receipt["finished"],"time")
    cases=list(rows("cases"))
    primary=[r for r in cases if r["window"]=="full"]
    check(all(not r["net"] and r["unpriced_at"] for r in primary),"full path gap")
    check(all(not r["net"] and r["endpoint_net"] for r in rows("passive") if r["window"]=="full"),"passive gaps")
    check(all(r["passes"]=="False" for r in rows("comparisons")),"gate")
    scopes=[subset("earlier",False),subset("legacy",False),subset("legacy",True)]
    facts=dict(analysis="Post-run summary only. No reselection or repricing. Monthly dollar values rounded half up.",
               source_receipt=PROOF,code_sha256=digest(Path(__file__)),independent_match=digest(HERE/"review"/"Match.json"),
               full_scenarios=len(primary),full_unresolved=sum(not r["net"] for r in primary),
               most_sales_any_scenario=max(int(r["sales"]) for r in cases),gates_passed=0,
               year_crossings=list(dict.fromkeys((r["symbol"],r["omitted"],r["entry_utc"],r["exit_utc"])
                                                for r in rows("cross_year"))),monthly_sensitivity=scopes)
    file=HERE/"Findings.json"
    body=canonical(facts)
    if not file.exists():
        with file.open("xb") as f:f.write(body)
    check(body==file.read_bytes(),"post-run arithmetic")
    print("Summary verified",digest(file))

if __name__=="__main__":main()
