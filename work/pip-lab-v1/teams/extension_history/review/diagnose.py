"""Independent diagnostic denominators. A monthly average describes resets only."""
from collections import Counter
import json
from pathlib import Path
from reproduce import HERE,certify,sha,persist,ym


def mean(values):
    return sum(values)/len(values) if values else None


def resolved(rows,r):
    return [row[r] for row in rows if row[r] is not None]


def paired(rows,x,y):
    common=[r for r in rows if r[x] is not None and r[y] is not None]
    lead=[r[x] for r in common]
    comparator=[r[y] for r in common]
    differences=[a-b for a,b in zip(lead,comparator)]
    stripped=list(common)
    best_month=None
    if lead and max(lead)>0:best_month=stripped.pop(lead.index(max(lead)))["start"]
    return dict(priced=len(common),unpriced=len(rows)-len(common),mean_renew=mean(lead),mean_reference=mean(comparator),
                mean_difference=mean(differences),higher=sum(d>0 for d in differences),
                equal=differences.count(0),lower=sum(d<0 for d in differences),
                removed_winner=best_month,mean_renew_without_top=mean([r[x] for r in stripped]),
                mean_difference_without_top=mean([r[x]-r[y] for r in stripped]))


def months(rows):
    return dict(total=len(rows),fixed_missing=sum(r["fixed"] is None for r in rows),
                renewal_missing=sum(r["renew"] is None for r in rows),
                fixed_idle=sum(r["idle_fixed"] for r in rows),renewal_idle=sum(r["idle_renew"] for r in rows),
                mean_renew_priced=mean(resolved(rows,"renew")),mean_fixed_priced=mean(resolved(rows,"fixed")),
                **{k:paired(rows,"renew",k) for k in ("fixed","cash","btc","first")})


def screen(book):
    fixed=book["fixed","standard",""]["summary"]
    obs=book["renew","standard",""]
    path=obs["summary"]
    n=path["net"]
    omission=[r["summary"]["net"] for (method,scenario,drop),r in book.items() if drop and scenario=="standard"]
    certify(len(omission)==7,"omissions")
    def gt(a,b=0):return None if a is None or b is None else a>b
    checks=dict(extension=path["extensions"]>0,at_least_100=path["sales"]>=100,
                fewer=gt(fixed["sales"],path["sales"]) if n is not None and fixed["net"] is not None else None,
                cheaper=gt(fixed["friction"],path["friction"]) if n is not None and fixed["net"] is not None else None,
                cash=gt(n),fixed=gt(n,fixed["net"]),btc=gt(n,obs["btc"]["net"]),first=gt(n,obs["first"]["net"]),
                stress=gt(book["renew","stress",""]["summary"]["net"]),sale15=gt(book["renew","sale15",""]["summary"]["net"]),
                omit=gt(min(omission)) if None not in omission else None,
                **{k:gt(path[k]) for k in ("without_sale","without_month","without_asset")})
    return {"passed":all(checks.values()),"failed":[k for k,v in checks.items() if v is False],
            "unknown":[k for k,v in checks.items() if v is None],"priced_omissions":7-omission.count(None),
            "positive_omissions":sum(x is not None and x>0 for x in omission)}


def historical_summary(book):
    x=book["renew","standard",""]
    y=book["fixed","standard",""]
    n=x["summary"]
    f=y["summary"]
    complete=None not in (n["net"],f["net"])
    shifts=[t for t in x["trades"] if ym(t["entry"])[:4]!=ym(t["exit"])[:4]]
    return dict(renew=n["net"],fixed=f["net"],cash=0,btc=x["btc"]["net"],first=x["first"]["net"],
                idle_renew=n["net"] is not None and n["sales"]==0,idle_fixed=f["net"] is not None and f["sales"]==0,
                start=x["start"],end=x["end"],strict=x["prior_coverage"],sales_renew=n["sales"],sales_fixed=f["sales"],
                missing_renew=n["unpriced_at"],missing_fixed=f["unpriced_at"],settled_renew=n["closed_net"],
                settled_fixed=f["closed_net"],extended=n["extensions"],continued_positions=n["extended_sales"],
                gross_difference=n["raw"]-f["raw"] if complete else None,
                friction_saved=f["friction"]-n["friction"] if complete else None,
                extra_renewal_proceeds=n["extension_delta"],
                other_difference=n["net"]-f["net"]-n["extension_delta"] if complete else None,
                year_crossings=[dict(symbol=r["symbol"],entry=r["entry"],exit=r["exit"],credited_month=ym(r["exit"])) for r in shifts],
                stress=book["renew","stress",""]["summary"]["net"],sale15=book["renew","sale15",""]["summary"]["net"],
                **{k:n[k] for k in ("without_sale","without_asset","without_month")},**screen(book))


def main():
    source=HERE/"Independently-replayed.jsonl"
    receipt=json.loads((HERE/"Replay-receipt.json").read_bytes())
    certify(sha(source)==receipt["sha256"],"source")
    next_window={}
    report={"A":{},"B":{}}
    import itertools
    with source.open("rb") as f:
        def group(row):return row["market"],row["period"],row["start"]
        for (k,p,m),chunk in itertools.groupby((json.loads(line) for line in f),group):
            book={(r["rule"],r["scenario"],r["omitted"]):r for r in chunk}
            certify(len(book)==36,"cost and omission paths")
            report[k][p,m]=historical_summary(book)
    output={"source":receipt["sha256"],"code":sha(Path(__file__).resolve()),"unit":"millionths of a dollar"}
    for key,all_windows in report.items():
        monthly=[r for (p,m),r in all_windows.items() if p=="month"]
        strict=[r for r in monthly if r["strict"]]
        annual={m:r for (p,m),r in all_windows.items() if p=="year"}
        phases={m:r for (p,m),r in all_windows.items() if p=="half"}
        whole=next(r for (p,m),r in all_windows.items() if p=="full")
        certify(len(monthly)==(23 if key=="A" else 48) and len(strict)==(0 if key=="A" else 28),"window counts")
        if key=="B":certify({k:v for k,v in annual["2024-01"].items() if k!="strict"}==
                            {k:v for k,v in monthly[-1].items() if k!="strict"},"duplicate interval")
        output[key]=dict(continuous=whole,clipped_years=annual,halves=phases,reset_months=months(monthly),
                         strict_reset_months=months(strict) if strict else None,
                         windows=len(all_windows),passing=sum(r["passed"] for r in all_windows.values()))
    persist(HERE/"Diagnostics.json",output)
    for k in ("A","B"):
        print("Basket",k,output[k]["continuous"],output[k]["passing"])
        print("Monthly",output[k]["reset_months"]["fixed"],"strict",output[k]["strict_reset_months"]["fixed"] if k=="B" else "")


if __name__=="__main__":main()
