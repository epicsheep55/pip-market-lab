"""Descriptive diagnostics. No stitching of calendar resets or substitution of zero."""
from collections import Counter
from statistics import mean
from seal import check
from markets import engine,iso


def annual(table,key,ledger,row):
    """Break down actual ledger sales by UTC settlement year with carry and gap labels."""
    start,end=row["start"],row["end"]
    y0,y1=int(start[:4]),int(end[:4])
    gap=iso(row["unpriced_at"])[:4]
    total=0
    for y in range(y0,y1+1):
        y=str(y)
        a,b=max(start,y+"-01"),min(end,str(int(y)+1)+"-01")
        if b<=a:continue
        closed=[v for v in ledger if iso(v["exit"])[:4]==y]
        blocked=bool(gap and y>gap)
        status="after_gap" if blocked else "halted" if y==gap else "settlement_year"
        incoming=sum(iso(t["entry"])[:4]<y for t in closed)
        outgoing=sum(iso(t["entry"])[:4]<=y<iso(t["exit"])[:4] for t in ledger)
        if gap:
            incoming+=int(iso(row["open_entry"])[:4]<y<=gap)
            outgoing+=int(iso(row["open_entry"])[:4]<=y<gap)
        earned=sum(t["net"] for t in closed)
        total+=earned
        table.add(dict(**key,year=y,start=a,end=b,status=status,sales=None if blocked else len(closed),
                  closed_net=None if blocked else earned,enters_with_position=None if blocked else incoming,
                  carries_out=outgoing if status=="settlement_year" else None))
    check(total==row["closed_net"],"year attribution")


def mean_micro(vals):
    return round(mean(vals),6) if vals else None


def monthly(table,group,observations):
    panels=[("all",observations)]
    panels.extend(("year-"+y,[r for r in observations if r[0][:4]==y]) for y in sorted({v[0][:4] for v in observations}))
    if group=="legacy":
        for n,cohort in (("phase-1",observations[:24]),("phase-2",observations[24:])):
            panels.append((n,cohort))
            panels.append((n+"-strict",[t for t in cohort if t[1]]))
        panels.append(("strict",[t for t in observations if t[1]]))
        panels.append(("outside-strict",[t for t in observations if not t[1]]))
    for title,sample in panels:
        for scenario in engine.COSTS:
            entries=[(date,paths["renew",scenario,""],paths["fixed",scenario,""],hold[scenario,"btc"],hold[scenario,"first"])
                     for date,strict,paths,hold in sample]
            priced=[z for z in entries if z[1]["net"] is not None]
            fixed_priced=[z for z in entries if z[2]["net"] is not None]
            idle=sum(r[1]["sales"]==0 for r in priced)
            row=dict(group=group,subset=title,scenario=scenario,total=len(entries),
                     resolved=len(priced),unresolved=len(entries)-len(priced),idle=idle,
                     no_quorum=sum(z[1]["status"]=="no_quorum" for z in priced),
                     no_signal=sum(z[1]["status"]=="no_signal" for z in priced),
                     missed_only=sum(z[1]["status"]=="entry_unavailable" for z in priced),
                     active=len(priced)-idle,positive=sum(z[1]["net"]>0 for z in priced),
                     sales_before_gaps=sum(z[1]["sales"] for z in entries if z[1]["net"] is None),
                     sales_resolved=sum(z[1]["sales"] for z in priced),resolved_fixed=len(fixed_priced),
                     fixed_sales_resolved=sum(z[2]["sales"] for z in fixed_priced),
                     fixed_idle=sum(z[2]["sales"]==0 for z in fixed_priced),
                     continued_positions=sum(z[1]["continued_positions"] for z in priced),
                     extensions=sum(z[1]["extensions"] for z in priced),mean_renew=mean_micro([z[1]["net"] for z in priced]),
                     mean_fixed=mean_micro([z[2]["net"] for z in fixed_priced]),
                     mean_renew_active=mean_micro([z[1]["net"] for z in priced if z[1]["sales"]]))
            best,month=max(((z[1]["net"],z[0]) for z in priced if z[1]["net"]>0),default=(None,""))
            other=[z for z in priced if z[0]!=month]
            row.update(strongest_month=month,strongest_net=best,remaining_months=len(other),
                       remaining_renew_mean=mean_micro([z[1]["net"] for z in other]))
            for k,name in ((2,"fixed"),(3,"btc"),(4,"first")):
                eligible=[z for z in priced if z[k]["net"] is not None]
                paired=[z[1]["net"]-z[k]["net"] for z in eligible]
                apart=[z[1]["net"]-z[k]["net"] for z in eligible if z[0]!=month]
                denom=len(paired)
                row.update({name+"_pairs":denom,
                            name+"_beat":sum(v>0 for v in paired),
                            name+"_tie":sum(v==0 for v in paired),
                            name+"_renew_mean":mean_micro([z[1]["net"] for z in eligible]),
                            name+"_comparison_mean":mean_micro([z[k]["net"] for z in eligible]),
                            name+"_difference":mean_micro(paired),name+"_remaining_pairs":len(apart),
                            name+"_remaining_difference":mean_micro(apart)})
                if k==2:
                    row.update(paired_sales_renew=sum(z[1]["sales"] for z in eligible),
                               paired_sales_fixed=sum(z[2]["sales"] for z in eligible),
                               paired_friction_saved_mean=mean_micro([z[2]["friction"]-z[1]["friction"] for z in eligible]),
                               paired_gross_change_mean=mean_micro([z[1]["raw"]-z[2]["raw"] for z in eligible]))
            table.add(row)
