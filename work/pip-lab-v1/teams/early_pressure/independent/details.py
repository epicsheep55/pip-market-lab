"""An independently sealed detail pass after the main scores. No identities leave RAM."""
from collections import Counter
from datetime import UTC,datetime
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import measure
from measure import core
from pricing import gas,TICKET
from selection import overlap


def seal(mode):
    addendum=measure.lock("verify")
    pins={k:core.sha(HERE/k) for k in ("Detail-scope.md","details.py","opening.json","late.json")}
    core.require(pins["opening.json"]=="48c9daabf3bd7bce7929fac101846cf05c9f78398c49eee1df1d1221e71503fa",
                 "Original opening measurement")
    core.require(pins["late.json"]=="1ccb0015ce17f645f2f834960cd362c56f9fecc1b7d04bb0703ee05799477c3d",
                 "Original late measurement")
    target=HERE/"Detail-freeze.json"
    if mode=="freeze" and not target.exists():
        core.archive(target.name, dict(utc=datetime.now(UTC).isoformat(),groups=addendum,inputs=pins))
    stored=core.load(target)
    core.require(stored["groups"]==addendum and stored["inputs"]==pins,"Supplement changed")
    return core.sha(target)


def threshold_row(path):
    series=[]
    entry=path.acquisition if isinstance(path.acquisition,str) else "priced"
    for j in range(3,16):
        quote=path.quotes[j]
        if type(quote) is int:
            change=quote-TICKET-gas(path.prices[j])-gas(path.prices[0])
            series.append((j,change))
    core.require(entry=="priced" or len(series)==0,"Sale without purchase")
    high=max((cash for _,cash in series),default=None)
    first=next((j for j,cash in series if cash==high),None)
    output=dict(entry=entry,prices=len(series),peak_window=first,peak_change=high)
    for label,limit in (("large",62_000),("double",620_000)):
        windows=[j for j,cash in series if cash>=limit]
        if windows:
            state="witnessed"
        elif len(series)<13:
            state="unknown"
        else:
            state="below"
        output[label]=state
        output["first_"+label]=min(windows,default=None)
    return output


def ordinal(path, ordered, score, contents):
    return dict(activity_rank=ordered[path.key],pressure_rank=score[path.key],**contents[path.key])


def strong(ordered):
    highest=max((r["peak_change"] for r in ordered if r["prices"]),default=None)
    return [r for r in ordered if r["prices"] and r["peak_change"]==highest]


def detail(selection,priced):
    main=measure.extra(selection,priced)
    label={0:"original",1380:"shifted"}[selection.shift]
    already=prior[label]["moves"]
    # price_archive is called in the frozen order, at 75 then 150 bp.
    cut=("75","150")[len(payload[label])]
    core.require(main==already[cut],"Earlier aggregate changed")
    groups={k:list(v) for k,v in selection.top.items()}
    seen={k:{p.key for p in group} for k,group in groups.items()}
    either=seen["pressure"]|seen["activity"]
    groups["eligible"]=selection.eligible
    groups["excluded"]=selection.excluded
    groups["active"]=selection.raw
    groups["outside_pressure"]=[p for p in selection.eligible if p.key not in seen["pressure"]]
    groups["outside_activity"]=[p for p in selection.eligible if p.key not in seen["activity"]]
    groups["outside_both"]=[p for p in selection.eligible if p.key not in either]
    groups["shared"]=[p for p in selection.eligible if p.key in seen["pressure"]&seen["activity"]]
    report={}
    rows={k:threshold_row(path) for k,path in priced.items()}
    for bucket,roster in groups.items():
        per=[rows[p.key] for p in roster]
        stats={"entry_status":dict(Counter(r["entry"] for r in per))}
        core.require(sum(r["prices"] for r in per)==main[bucket]["priced_comparisons"],"Price coverage")
        for short,metric in (("ten","large"),("double","double")):
            complete=sum(r[metric]=="witnessed" and r["prices"]==13 for r in per)
            core.require(complete==main[bucket]["complete"]-main[bucket][short]["below"],"Complete cross")
            stats[metric]=complete
        report[bucket]=stats
    ordered={p.key:i for i,p in enumerate(selection.eligible,1)}
    scores={p.key:i for i,p in enumerate(selection.order,1)}
    ranks=[ordinal(p,ordered,scores,rows) for p in selection.eligible]
    unpicked=[r for r in ranks if r["activity_rank"]>3 and r["pressure_rank"]>3]
    witnessed=[r for r in ranks if r["large"]=="witnessed"]
    core.require(len(witnessed)==main["eligible"]["ten"]["witness"],"Unexpected witness count")
    selected={name:[dict(rank=i,**rows[p.key]) for i,p in enumerate(roster,1)]
              for name,roster in selection.top.items()}
    later={}
    for name,roster in selection.top.items():
        checks=Counter()
        for p in roster:
            for q in priced[p.key].quotes[1:]:
                checks["usable" if type(q) is int else q]+=1
        later[name]=dict(checks)
    positive={k:[p.score>0 for p in v] for k,v in selection.top.items()}
    tie=len(selection.order)>=4 and selection.order[2].score==selection.order[3].score
    payload[label][cut]=dict(selected=selected, groups=report, witnessed=witnessed,
                             strongest_retained=strong(ranks),strongest_outside_both=strong(unpicked),
                             later_quality=later,positive=positive,tie_at_boundary=tie)
    membership[label]=dict(archive=selection.earlier,eligible=selection.eligible,**selection.top)
    return main


if __name__=="__main__":
    try:
        mode=sys.argv[1]
        before=seal(mode)
        if mode=="freeze":
            print("Ordinal addendum frozen",before)
        else:
            core.require(mode in ("opening","late"),"Window")
            payload={"original":{},"shifted":{}}
            membership={}
            prior=core.load(HERE/(mode+".json"))["periods"]
            measure.original=core.describe
            core.describe=detail
            core.run(mode)
            core.require(before==seal(mode),"Drift")
            common={group:overlap(membership["original"][group],membership["shifted"][group])
                    for group in ("archive","eligible","activity","pressure")}
            core.archive("Details-"+mode+".json",dict(source=before,within_archive=common,periods=payload))
            print("Details complete",mode)
    except Exception as exc:
        print("Stopped",type(exc).__name__)
        tb=exc.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno)
            tb=tb.tb_next
        raise SystemExit(1)
