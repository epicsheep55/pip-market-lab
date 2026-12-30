"""Cross-check the sealed anonymous study against the independent role ceiling."""
from collections import Counter
from datetime import UTC,datetime,timedelta
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SCOPE=HERE.parents[1]/"scope"
FOLDER=HERE.parents[2]/"operator/study"
SEALS="c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
SCOPE_SEAL="9cb628236ae7d0798768cc2966c652b48b6c7cd2753592e888c79339029555a7"


def read(path,pin):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=pin:
        raise ValueError("Seal mismatch "+path.name)
    def unique(items):
        if len(dict(items))!=len(items):
            raise ValueError("Duplicate object keys")
        return dict(items)
    return json.loads(data,object_pairs_hook=unique)


def index(records):
    table={(x["position"],x["slot"]):x for x in records}
    assert len(table)==len(records)
    return table


def stamp(us):
    return (datetime(1970,1,1,tzinfo=UTC)+timedelta(microseconds=us)).isoformat()


def load():
    scope=read(SCOPE/"Agreement.json",SCOPE_SEAL)
    info=read(SCOPE/"residual/Scope.json",scope["files"]["residual/Scope.json"])
    pins=read(FOLDER/"Seals.json",SEALS)
    assert set(pins)=={"Research.json","Detail.json","Observations.json","Round1.json","Round2.json","Round3.json"}
    records={name:read(FOLDER/"one"/name,key) for name,key in pins.items()}
    study=records["Research.json"]
    detail=records["Detail.json"]
    observed=records["Observations.json"]
    assert sha256((FOLDER/"release.py").read_bytes()).hexdigest()==study["code"]==scope["release"]
    assert study["sealed_us"] < study["start_us"]==observed["start_us"]
    assert study["until_us"]==observed["until_us"]
    assert not detail["authorization"] and detail["halt"] is None
    assert study["profile"]["reference_only"] and study["profile"]["equity"]==10
    assert study["synthetic_sizing"]["reference_only"] and study["synthetic_sizing"]["equity"]==8
    assert "".join(study["scheduled"])=="ABBABAABABBA"
    previous=pins["Research.json"]
    cycles=[]
    requests=[]
    for i in range(1,4):
        name=f"Round{i}.json"
        part=records[name]
        assert part["previous"]==previous and part["halt"] is None
        previous=pins[name]
        cycles.extend(part["cycles"])
        requests.extend(part["requests"])
    assert detail["terminal"]==previous and cycles==observed["cycles"] and requests==detail["requests"]
    assert len(cycles)==len(detail["screens"])==12
    return study,cycles,detail,info


def assemble():
    study,cycles,detail,info=load()
    votes=index(detail["diagnostics"])
    legs=index(detail["details"])
    entries=index([x for x in detail["requests"] if x["kind"]=="entry"])
    assert Counter(x["kind"] for x in detail["requests"])==dict(entry=5,price=4)
    blocked=set(info["reference_no"])|set(info["absent_requirements"])
    roles=blocked|set(info["conditional"])
    assert len(roles)==12 and len(blocked)==8
    previous=study["start_us"]
    selected=set()
    first_cohort={r["coin"] for r in cycles[0]["rows"]}
    series=[]
    for pos,(cycle,screen) in enumerate(zip(cycles,detail["screens"],strict=True),1):
        assert cycle["position"]==pos==screen["position"]
        assert previous<=cycle["screen_us"]<=cycle["review_us"]<study["until_us"]
        previous=cycle["review_us"]
        assert screen["health"]["state"]=="partial"
        assert [r["slot"] for r in cycle["rows"]]==[1,2,3]
        assert len({r["coin"] for r in cycle["rows"]})==3
        for x in cycle["rows"]:
            slot=x["slot"]
            k=(pos,slot)
            q= votes.pop(k)
            path=legs.pop(k)
            first=x["coin"] not in selected
            selected.add(x["coin"])
            assert x["selected"] is True and x["started"] is False
            assert type(q["chart_ready"]) is bool and q["faults"]==0
            assert set(q["votes"])==roles and all(type(v) is bool for v in q["votes"].values())
            support={key for key,value in q["votes"].items() if value}
            assert not support & blocked and len(support)==q["yes"]
            assert ("repeat"!=q["reason"])==first
            assert {500000:400000,750000:600000}[x["amount"]]==q["target_8"]
            assert path["measures"] is None
            price_code=None
            method=None
            if q["reason"]=="assigned":
                attempt=x["attempt"]
                assert x["preflight"] is True and path["dispatches"]==1
                assert attempt["amount"]==x["amount"] and attempt["event"]=="entry_refused"
                method=attempt["method"]
                assert (method,attempt["bps"])=={"A":("order",74),"B":("build",75)}[study["scheduled"][pos-1]]
                req=entries.pop(k)
                assert cycle["screen_us"]<=req["us"]<=cycle["review_us"]
                assert path["begin_ns"]<=req["ns"]<=path["finish_ns"]<=path["review_ns"]
                assert all(q["flags"][f] for f in ("safety","macro","migration","recent_sale","tape_checked"))
                assert q["macro_observed"] and not q["rug"]
                ceiling=info["followup"]["without_verified_quote_upper_bound"]
                price_code=attempt["reason"]
                assert support=={"RUG_GUARD","MIGRATION"}
            else:
                assert x["attempt"] is None and path["dispatches"]==0 and k not in entries
                if first:
                    assert q["reason"]=="safety_refused" and q["rug"] and x["preflight"] is False
                    assert not any(q["flags"][f] for f in ("migration","recent_sale","macro","safety"))
                    ceiling=0
                else:
                    assert not q["flags"] and x["preflight"] is None
                    ceiling=info["followup"]["repeat_mint_upper_bound"]
                assert not support
            assert len(support)<=ceiling
            # Keep the exact observation in one row. No borrowed chart or earlier proof.
            series.append(dict(position=pos,slot=slot,coin=x["coin"],pool=x["pool"],
                first=first,original_three=x["coin"] in first_cohort,reason=q["reason"],
                price_code=price_code,method=method,safety=q["rug"],
                reference=x["amount"],label=q["target_8"],chart=q["chart_ready"],
                yes=sorted(support),row_upper=ceiling))
    assert not (votes or legs or entries) and len(series)==36
    return series,cycles,info


def count(items):
    roles=Counter(k for r in items for k in r["yes"])
    return dict(slots=len(items),markets=len({(r["coin"],r["pool"]) for r in items}),
        distinct_coins=len({r["coin"] for r in items}),fresh_selections=sum(r["first"] for r in items),
        repeats=sum(not r["first"] for r in items),chart_ready=sum(r["chart"] for r in items),
        assigned=sum(bool(r["method"]) for r in items),safety_refused=sum(bool(r["safety"]) for r in items),
        chart_and_assigned=sum(r["chart"] and bool(r["method"]) for r in items),
        observed_yes=sum(roles.values()),roles=dict(roles),possible_given_stage=sum(r["row_upper"] for r in items),
        max_yes=max((len(r["yes"]) for r in items),default=0),
        votes_per_review=dict(sorted(Counter(str(len(r["yes"])) for r in items).items())))


def check():
    rows,cycles,scope=assemble()
    groups={"all":rows,"first":[r for r in rows if r["first"]],
            "repeat":[r for r in rows if not r["first"]],
            "assigned":[r for r in rows if r["method"]],
            "safety":[r for r in rows if r["safety"]],
            "first_screen":[r for r in rows if r["position"]==1],
            "original_three_all":[r for r in rows if r["original_three"]],
            "other_markets":[r for r in rows if not r["original_three"]],
            "first_after_screen_one":[r for r in rows if r["position"]>1 and r["first"]]}
    groups.update({"slot_"+str(slot):[r for r in rows if r["slot"]==slot] for slot in (1,2,3)})
    groups.update({str(raw):[r for r in rows if r["reference"]==raw] for raw in (500000,750000)})
    report={k:count(v) for k,v in groups.items()}
    ref={r["coin"]:r["reference"] for r in groups["first"]}
    different_size=[r for r in groups["repeat"] if ref[r["coin"]]!=r["reference"]]
    assert all(r["reference"]==500000 and ref[r["coin"]]==750000 for r in different_size)
    assignments=[{k:r[k] for k in ("position","slot","method","reference","label","chart","price_code","yes")}
                 for r in groups["assigned"]]
    return dict(source_seals=SEALS,prior_scope=SCOPE_SEAL,
        observed_start=stamp(cycles[0]["screen_us"]),observed_last_review=stamp(cycles[-1]["review_us"]),
        elapsed_us=cycles[-1]["review_us"]-cycles[0]["screen_us"],screens=len(cycles),partial_discovery=12,
        observed=report,assignments=assignments,
        actual_support=dict(sorted(Counter(k for r in rows for k in r["yes"]).items())),
        refused_prices=dict(Counter(r["price_code"] for r in groups["assigned"])),
        repeated_amount_changed=len(different_size),changed_amount_chart_ready=sum(r["chart"] for r in different_size),
        assigned_charts=[[r["position"],r["slot"]] for r in groups["assigned"] if r["chart"]],
        incomplete_entry_pairs=len(assignments),complete_pairs=0,
        upper_given_existing_refusals=report["all"]["max_yes"]+len(scope["absent_requirements"]),
        upper_richer_reference=scope["upper_bound"]+len(scope["absent_requirements"]),
        minimum_votes=scope["quorum"],both_veto_roles_yes=0,paired_eight_dollar_quotes=0,
        qualifying_sales=0)
