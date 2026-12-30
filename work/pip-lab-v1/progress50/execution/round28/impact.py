"""Anonymous accounting only. Preserve scanner order and never export individual rows."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from decimal import Decimal
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
SAMPLE=HERE.parents[1]/"steps"/"impact"
PLAN="c0613ef7dbe9455097eb8b8f4cafabf8967ba77dba9fcd289858ddc1e281ea8d"
spec=spec_from_file_location("private_diagnostic_rules",HERE.parent/"round26/diagnose.py")
prior=module_from_spec(spec)
spec.loader.exec_module(prior)
prior.START=int(datetime(2026,12,29,22,42,tzinfo=timezone.utc).timestamp())
prior.END=prior.START+600
require=prior.require
WORDS={
    "side":{"buy","sale","unknown"},
    "impact_kind":{"above","boundary","missing","invalid","unclear","none"},
    "band":{"le1","1to2","2to5","5to10","gt10","unknown"},
    "base":{"SOL","USDC","other"},
}
EXTRA=set(WORDS)|{"route_also","exit_skipped"}
CHANGE=("side","impact_kind","band","route_also","exit_skipped","base","macro_reason",
        "quote_reason","quote","migration","rug","macro","guard","market","fee","back","threshold")


def classify(r):
    kind=r["impact_kind"]
    if r["route_also"]:
        return "route_only" if kind=="none" else "mixed_route_impact"
    if kind=="above":
        if r["band"]=="le1":
            return "conflicting_band"
        return "above_"+r["side"]
    return kind


def validate(raw):
    rows=json.loads(raw.decode("utf-8"),object_pairs_hook=prior.unique,parse_float=Decimal,
                    parse_constant=lambda _: require(False,"nonfinite number"))
    require(type(rows) is list,"expected an array")
    seen,labels,times=set(),set(),[]
    for i,r in enumerate(rows):
        require(type(r) is dict and r.keys()==prior.FIELDS|EXTRA,"wrong fields")
        require(all(type(r[k]) is str and r[k] in v for k,v in WORDS.items()),"unknown category")
        require(type(r["route_also"]) is bool and type(r["exit_skipped"]) is bool,"invalid flag")
        require(not (r["exit_skipped"] and r["quote"]),"skipped sale cannot have a price")
        stamp,market=prior.check_row({k:r[k] for k in prior.FIELDS},i)
        key=(r["asset"],r["cycle"])
        require(key not in seen,"duplicate asset in cycle")
        seen.add(key)
        labels.update((r["asset"],r["pool"]))
        times.append(stamp)
        r["market"]=market
        r["guard"]=market and r["migration"] and r["rug"]
        r["category"]=classify(r)
    require(not labels or max(labels)==len(labels),"label gap")
    ticks=sorted(set(times))
    left=ticks[0]-prior.START if ticks else None
    right=prior.END-ticks[-1] if ticks else None
    gap=max((b-a for a,b in zip(ticks,ticks[1:])),default=0) if ticks else None
    value=lambda x:None if x is None else float(x)
    coverage=dict(ok=bool(ticks) and left<=90 and right<=90 and gap<=120,
                  start_seconds=value(left),end_seconds=value(right),max_gap_seconds=value(gap),
                  time_reversals=sum(b<a for a,b in zip(times,times[1:])))
    return rows,coverage


def tally(rows,field):
    return dict(Counter(r[field] for r in rows))


def key(r):
    return r["pool"],r["principal"]


def pass_cost(r):
    return r["quote"] and r["back"]>=r["threshold"]


def metrics(rows):
    return dict(rows=len(rows),cycles=len({r["cycle"] for r in rows}),
                distinct_markets=len({(r["asset"],r["pool"]) for r in rows}),
                pools=len({r["pool"] for r in rows}),pool_sizes=len({key(r) for r in rows}),
                market_sizes=len({(r["asset"],*key(r)) for r in rows}),
                observed_direction_or_pair=sum(r["side"]!="unknown" or r["quote"] for r in rows),
                market=sum(r["market"] for r in rows),guard=sum(r["guard"] for r in rows),
                macro_yes=sum(r["macro"] for r in rows),usable=sum(r["quote"] for r in rows),
                cost_threshold_met=sum(pass_cost(r) for r in rows),
                category=tally(rows,"category"),quote_reasons=tally(rows,"quote_reason"))


def repeats(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    first=[g[0] for g in groups.values()]
    later=[r for g in groups.values() for r in g[1:]]
    changes=Counter()
    transitions=Counter()
    changed=0
    for g in groups.values():
        a=g[0]
        for b in g[1:]:
            fields=[k for k in CHANGE if a[k]!=b[k]]
            changed+=bool(fields)
            changes.update(fields)
            if a["category"]!=b["category"]:
                transitions[(a["category"],b["category"])]+=1
    def gains(predicate):
        return sum(not predicate(g[0]) and any(predicate(r) for r in g[1:]) for g in groups.values())
    return dict(first=metrics(first),later=metrics(later),
                repeated_keys=sum(len(g)>1 for g in groups.values()),
                changed_later_rows=changed,changes_from_first=dict(changes),
                changed_categories=[dict(first=a,later=b,count=n) for (a,b),n in sorted(transitions.items())],
                keys_first_guard_later=gains(lambda r:r["guard"]),
                keys_first_price_later=gains(lambda r:r["quote"]),
                keys_first_known_leg_later=gains(lambda r:r["side"]!="unknown"),
                keys_first_known_band_later=gains(lambda r:r["band"]!="unknown"),
                keys_later_higher_minimum=sum(g[0]["quote"] and any(
                    r["quote"] and r["back"]>g[0]["back"] for r in g[1:]) for g in groups.values()),
                keys_first_macro_yes_later=gains(lambda r:r["macro"]),
                keys_first_threshold_pass_later=gains(pass_cost))


def cohort(rows,original_first):
    base=metrics(rows)
    before=[r for r in rows if r["i"] in original_first]
    flags=Counter((r["impact_kind"],r["side"],r["band"],r["route_also"],r["exit_skipped"]) for r in rows)
    base.update(side=tally(rows,"side"),band=tally(rows,"band"),impact_kind=tally(rows,"impact_kind"),
                pool_base=tally(rows,"base"),sizes=tally(rows,"principal"),macro_reasons=tally(rows,"macro_reason"),
                inferred_differences=sum(r["macro_reason"]!=r["inferred"] for r in rows),
                route_also=sum(r["route_also"] for r in rows),
                exit_skipped=sum(r["exit_skipped"] for r in rows),
                classified=[dict(kind=k,side=s,band=b,route_also=route,exit_skipped=skip,count=n)
                            for (k,s,b,route,skip),n in sorted(flags.items())],
                within_group=repeats(rows),first_before_filter=metrics(before),
                keys_hidden_by_filtering_later=base["pool_sizes"]-len(before))
    return base


def evaluate(raw):
    rows,coverage=validate(raw)
    first={}
    for r in rows:
        first.setdefault(key(r),r["i"])
    original_first=set(first.values())
    guard=[r for r in rows if r["guard"]]
    targets=[r for r in guard if r["principal"]==500000]
    return dict(rows_sha256=sha256(raw).hexdigest(),coverage=coverage,all=cohort(rows,original_first),
                guard=cohort(guard,original_first),guard50=cohort(targets,original_first),
                approval_granted=False,forward_trades=0)


if __name__=="__main__":
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.argv[1:]==["--verify"],"Python 3.12 -B -I -S required")
    require(sha256((SAMPLE/"Plan.md").read_bytes()).hexdigest()==PLAN,"changed plan")
    source=SAMPLE/"Rows.json"
    require(source.resolve()==source and source.is_file(),"projection unavailable")
    result=evaluate(source.read_bytes())
    print(json.dumps(result,sort_keys=True,indent=2))
    if not result["coverage"]["ok"]:
        raise SystemExit(1)
