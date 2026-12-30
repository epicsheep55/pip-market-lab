"""PIP-202. Freeze and replay the complete set of predeclared broad schedules."""
import csv
import gzip
import io
import json
import sys
from datetime import datetime, UTC
from itertools import combinations, product
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from replay import (ROOT, SOURCE, ROLES, FIXED, CAPITAL, HOUR, COSTS, SIZES, WINDOWS, check,
                    digest, table, as_json, start, value, source, roles_for, read_source, simulate)

MATCH_CODES={"Monthly":"Monthly","Role11":"Always11","Matched11":"Matched11"}


def encode(plan):
    return "-".join(map(str,plan))


def compact(s):
    out={k:v for k,v in s.items() if k not in {"unresolved","actions","count_by_asset","per_asset"}}
    for a in ("no_entry","cash","occupied","overlap","minimum","limit","bought","no_start","censored","halted"):
        out[a]=s["actions"].get(a,0)
    return out


def schedules(books,phase):
    months,actual,seeded,options,scores=roles_for(books,phase)
    named={"Monthly":actual,"Seed202":seeded}
    for r in ROLES:
        named[f"Matched{r:02d}"]=tuple(r if active else 0 for active in actual)
        named[f"Always{r:02d}"]=(r,)*6
    positives=set(product(*options))
    timing={tuple(10 if j in use else 0 for j in range(6))
            for use in combinations(range(6),sum(bool(r) for r in actual))}
    assert len(positives)==(300 if phase=="validation" else 20)
    assert len(timing)==(1 if phase=="validation" else 15)
    assert actual in positives and seeded in positives and named["Matched10"] in timing
    unique=sorted(set(named.values())|positives|timing)
    assert all(max(p)<=12 and min(p)>=0 for p in unique)
    return months,named,positives,timing,unique,options,scores


def match_rows(ours,reference,keys):
    def identity(r):
        return tuple(str(r[k]) for k in keys)
    left={identity(r):r for r in ours}
    right={identity(r):r for r in reference}
    assert len(ours)==len(left)==len(reference)==len(right)
    assert left.keys()==right.keys()
    count=0
    for k,row in right.items():
        for field,recorded in row.items():
            actual=left[k][field]
            check(("" if actual is None else str(actual))==recorded,
                  f"earlier row mismatch {k} {field} {actual} {recorded}")
            count+=1
    return dict(rows=len(right),fields=count)


def match_prior(summaries,orders,reviews,months,scores,controls,picks):
    earlier=json.loads((SOURCE/"Accounts.json").read_bytes())
    original=[r for r in earlier if r["group"]=="majors"]
    prior_choices=json.loads((SOURCE/"Choices.json").read_bytes())
    prior_controls=json.loads((SOURCE/"Controls.json").read_bytes())
    assert {k:v for k,v in prior_controls.items() if k.startswith("majors/")}==controls
    assert {k:v for k,v in prior_choices.items() if k.startswith("majors/")}==picks
    fields=0
    assert len(original)==len(summaries)==36
    for r in original:
        k=(r["phase"],r["sizing"],r["cost"],r["policy"])
        reconstructed=summaries[k]
        assert reconstructed.keys()==r.keys(),(k,reconstructed.keys()^r.keys())
        for field,v in r.items():
            assert reconstructed[field]==v,(k,field,v,reconstructed[field])
            fields+=1
    key=("phase","sizing","cost","policy")
    match=dict(accounts=dict(rows=len(original),fields=fields),choices=12,controls=len(controls))
    for title,data,columns in (("Scores",scores,("phase","month","role")),("Positions",orders,key+("decision",)),
                               ("Reviews",reviews,key+("decision",)),("Months",months,key+("month",))):
        match[title]=match_rows(data,read_source(title+".csv"),columns)
    return match


def baseline(ctl,case):
    gross,credit,net=value(FIXED,ctl["ratio"],case)
    return dict(cash=CAPITAL,entry=start(ctl["left"])+HOUR,entry_price=ctl["first"],
                exit=start(ctl["right"])-HOUR,exit_price=ctl["last"],sol_costs=gross-net,
                sol_final=CAPITAL+net,sol_gross=gross,sol_net=net,stake=FIXED,symbol="SOLUSDT")


def build():
    books,spot,labels,source_info=source()
    paths,policy_rows,monthly_rows,primary_sales,primary_reviews=[],[],[],[],[]
    prior_accounts,prior_sales,prior_reviews,prior_months={},[],[],[]
    choices,controls,scored,choices_table={},{},[],[]
    totals={}
    sales_buffer=io.StringIO(newline="")
    writer=None
    sales_count=0
    for phase in WINDOWS:
        months,named,positive,timing,unique,options,scores=schedules(books,phase)
        totals[phase]=dict(active=sum(bool(v) for v in named["Monthly"]),schedules=len(unique),
                           uniform_positive=len(positive),timing_subsets=len(timing),named=len(named))
        choices["majors/"+phase]=dict(zip(months,named["Monthly"],strict=True))
        scored.extend(scores)
        for i,m in enumerate(months):
            available=[r for r in scores if r["month"]==m]
            positives=tuple(v for v in options[i] if v)
            winner=named["Monthly"][i]
            choices_table.append(dict(phase=phase,month=m,source_phase=available[0]["source_phase"],
                prior=available[0]["prior_month"],eligible=sum(r["score"] is not None for r in available),
                positive_count=len(positives),positive_ids=encode(positives),selected=winner,
                selected_name=labels[winner-1] if winner else "Cash",
                previous_net=available[winner-1]["score"] if winner else None,
                prior_pending=sum(r["pending"] for r in available),prior_boundary=sum(r["boundary"] for r in available),
                prior_canceled=sum(r["no_entry"] for r in available),forced_positive=int(len(positives)==1),
                active=int(bool(winner)),seeded=named["Seed202"][i]))
        for cost in COSTS:
            controls[f"majors/{phase}/{cost}"]=baseline(spot[phase],cost)
        for sizing,cost in product(SIZES,COSTS):
            phase_key=dict(phase=phase,sizing=sizing,cost=cost)
            for plan in unique:
                aliases=[name for name,v in named.items() if v==plan]
                code=encode(plan)
                key=dict(**phase_key,schedule=code)
                s,orders,decisions,settlements=simulate(books[phase],months,plan,sizing,cost,trace=bool(aliases))
                # Do not use a complete subset as the expectation if one archive is absent.
                check(s["complete"],f"unresolved broad schedule {key}. Withhold all dependent comparisons.")
                row=compact(s)
                paths.append(dict(**key,policies=" ".join(aliases),positive=int(plan in positive),
                                  timing=int(plan in timing),**row))
                for m in settlements:
                    monthly_rows.append(dict(**key,**m))
                for order in orders:
                    item=dict(**key,**order)
                    if writer is None:
                        writer=csv.DictWriter(sales_buffer,list(item),lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(item)
                    sales_count+=1
                for policy in aliases:
                    policy_rows.append(dict(**key,policy=policy,**row))
                    primary_sales.extend(dict(**key,policy=policy,**order) for order in orders)
                    if policy in ("Monthly","Matched10","Always10","Always11","Matched11","Seed202"):
                        primary_reviews.extend(dict(**key,policy=policy,**d) for d in decisions)
                for old,revision in MATCH_CODES.items():
                    if revision not in aliases:
                        continue
                    k=dict(group="majors",phase=phase,policy=old,sizing=sizing,cost=cost)
                    month_history=[dict(**k,**m) for m in settlements]
                    prior_months.extend(month_history)
                    prior_sales.extend(dict(**k,**o) for o in orders)
                    prior_reviews.extend(dict(**k,**d) for d in decisions)
                    prior_accounts[phase,sizing,cost,old]=dict(**k,**s,months=month_history)
        print(phase,totals[phase],flush=True)
    check(len(paths)==sum(t["schedules"] for t in totals.values())*6,"coverage")
    receipt=match_prior(prior_accounts,prior_sales,prior_reviews,prior_months,scored,controls,choices)
    report=dict(task="PIP-202",phases=source_info,roles={str(i):s for i,s in enumerate(labels,1)},prior_match=receipt,
                coverage=totals,schedule_accounts=len(paths),scenario_rows=len(policy_rows),sales_rows=sales_count,
                all_complete=all(p["complete"] for p in paths),unpriced=sum(p["missing"] for p in paths))
    return {"InputChecks.json":as_json(report),"Scores.csv":table(scored),"Choices.csv":table(choices_table),
            "Controls.json":as_json(controls),"Paths.csv":table(paths),"Policies.csv":table(policy_rows),
            "Months.csv":table(monthly_rows),"Positions.csv":table(primary_sales),"Reviews.csv":table(primary_reviews),
            "AllSales.csv.gz":gzip.compress(sales_buffer.getvalue().encode(),compresslevel=5,mtime=0)}


def main(cmd):
    if sys.version_info[:2]!=(3,12) or not __debug__ or not sys.dont_write_bytecode:
        raise RuntimeError("Use Python 3.12 -I -S -B")
    methods={f:digest(ROOT/f) for f in ("Freeze.json","build.py","replay.py")}
    if cmd=="seal":
        with (ROOT/"Methods.json").open("xb") as f:
            f.write(as_json(dict(utc=datetime.now(UTC).isoformat(),sha256=methods)))
        return
    check(cmd in ("build","check") and methods==json.loads((ROOT/"Methods.json").read_bytes())["sha256"],"method lock")
    for filename,content in build().items():
        out=ROOT/filename
        if cmd=="build":
            with out.open("xb") as f:
                f.write(content)
        check(out.read_bytes()==content,filename)
        print(filename,len(content))


if __name__=="__main__":
    main(sys.argv[1])
