"""Compare two independent reconstructions and the retained PIP-195 broad tables."""
from collections import Counter,defaultdict
from datetime import UTC, datetime
from fractions import Fraction
from itertools import combinations,product
from pathlib import Path
from statistics import median
import csv
import gzip
import hashlib
import json
import sys

BASE=Path(__file__).resolve().parent
CASE=("phase","sizing","cost")
PATH=CASE+("schedule",)
FAMILY={"Positive":"positive","Matched":"constant","Timing":"timing"}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(name):
    with (BASE/name).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def load(name):
    return json.loads((BASE/name).read_bytes())


def key(r,keys=PATH):
    return tuple(r[k] for k in keys)


def index(records,keys=PATH):
    data={key(r,keys):r for r in records}
    assert len(data)==len(records),keys
    return data


def compare(ours,theirs,keys,name):
    a,b=index(ours,keys),index(theirs,keys)
    assert a.keys()==b.keys(),(name,len(a),len(b),list(a.keys()^b.keys())[:3])
    checked=0
    for i,r in b.items():
        for field,val in r.items():
            actual=str(a[i][field])
            assert actual==val,(name,i,field,actual,val)
            checked+=1
    return dict(file=name,rows=len(b),fields=checked,columns=list(theirs[0]))


def verify_sales(paths,months):
    """Check all chronological positions plus exact purchase identities from the critic."""
    events=defaultdict(list)
    examples=rows("reproduction/Trades.csv")
    requested={key(r) for r in examples}
    captured=[]
    balances=defaultdict(lambda:8_000_000)
    total=0
    with gzip.open(BASE/"AllSales.csv.gz","rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            i=key(r)
            previous=balances[i]
            stamp=int(r["decision"])
            if events[i]:
                assert events[i][-1][3]<stamp
            ts=int(r["entry"])
            observed=int(r["observed"])
            assert ts==stamp+3600 and ts<=observed
            assert previous==int(r["settled_before"])
            stake=620000 if r["sizing"]=="Flat" else int((previous*62)//8000000)*10000
            assert int(r["stake"])==stake>=420000
            assert stake+2*int(r["fee"])<=previous//10
            assert int(r["debit"])-stake==int(r["fee"])==int(r["credit"])-int(r["receipt"])
            assert int(r["available_open"])+int(r["debit"])==previous
            change=int(r["net"])
            assert int(r["gross"])-int(r["fees"])==int(r["receipt"])-int(r["debit"])==change
            balances[i]+=change
            assert int(r["settled_after"])==balances[i]
            events[i].append([r["symbol"],stamp,ts,observed,r["kind"]])
            total+=1
            if i in requested:
                captured.append(r)
    for r in paths:
        i=key(r)
        assert len(events[i])==int(r["sales"]) and balances[i]==int(r["final"])
        r["order_identity"]=hashlib.sha256(json.dumps(events[i],separators=(",",":")).encode()).hexdigest()
        assert int(r["exposed_hours"])==sum((t[3]-t[2])//3600+1 for t in events[i])
        hist=months[i]
        assert len(hist)==6
        locked=[m for m in hist if m["role"]=="0"]
        assert all(m["purchases"]=="0" for m in locked)
        r["requests"]=int(r["scheduled"])-int(r["overlap"])
        r["missed"]=r["overlap"]
        r["canceled"]=r["no_entry"]
        r["carry_into_cash"]=sum(int(m["from_prior_month"]) for m in locked)
        r["cash_exposed_hours"]=sum(int(m["exposed_hours"]) for m in locked)
        assert r["complete"]=="True" and r["missing"]=="0" and r["source_censored"]=="0"
        r["unresolved"]=""
    assert total==load("InputChecks.json")["sales_rows"]
    return compare(captured,examples,PATH+("decision",),"reproduction/Trades.csv"),total


def normalize_critic(records):
    for r in records:
        r["sizing"]=r.pop("size")
        r["schedule"]="-".join(str(int(v)) for v in r["schedule"].split("-"))
        if r.get("policy")=="Seeded":
            r["policy"]="Seed202"
    return records


def compare_distributions(paths,policies):
    """Match every exact rational mean and count, including all always-active rules."""
    controls=rows("reproduction/Distributions.csv")
    results=[]
    published=index(rows("Distribution.csv"),CASE+("comparison",))
    for r in controls:
        chosen=key(r,CASE)
        family=r["family"]
        if family in ("Always","Matched"):
            selection=[p for p in policies if key(p,CASE)==chosen and p["policy"].startswith(family)]
        else:
            selection=[p for p in paths if key(p,CASE)==chosen and p[FAMILY[family]]=="1"]
        named={p["policy"]:int(p["net"]) for p in policies if key(p,CASE)==chosen}
        v=[int(p["net"]) for p in selection]
        n=len(v)
        total=sum(v)
        count=[int(p["sales"]) for p in selection]
        a=dict(phase=r["phase"],sizing=r["sizing"],cost=r["cost"],family=family,count=n,
               sum_net=total,average_net=Fraction(total,n),median_net=Fraction(median(v)),minimum_net=min(v),maximum_net=max(v),
               positive_excluding_best=sum(int(p["without_best"])>0 for p in selection),min_sales=min(count),
               max_sales=max(count),at_least_100=sum(z>=100 for z in count),
               carried_into_cash=sum(int(p["carry_into_cash"])>0 for p in selection))
        for label,target in (("monthly",named["Monthly"]),("cash",0),("matched10",named["Matched10"])):
            a["above_"+label]=sum(z>target for z in v)
            a["equal_"+label]=v.count(target)
            a["below_"+label]=sum(z<target for z in v)
        if family!="Always":
            prior=published[chosen+(FAMILY[family],)]
            assert (int(prior["mean_final_numerator"]),int(prior["denominator"]))==(total+n*8000000,n)
            assert int(prior["above_monthly"])==a["above_monthly"]
            assert int(prior["above_cash"])==a["above_cash"]
            assert int(prior["tied_monthly"])==a["equal_monthly"]
        results.append(a)
    return compare(results,controls,CASE+("family",),"reproduction/Distributions.csv")


def verify():
    for filename,expected in load("Methods.json")["sha256"].items():
        assert digest(BASE/filename)==expected
    source=load("InputChecks.json")
    paths=rows("Paths.csv")
    month_rows=rows("Months.csv")
    policies=rows("Policies.csv")
    months=defaultdict(list)
    for m in month_rows:
        months[key(m)].append(m)
    matches=[]
    trade_match,total=verify_sales(paths,months)
    matches.append(trade_match)
    path_map=index(paths)
    for p in policies:
        base=path_map[key(p)]
        assert all(v==base[k] for k,v in p.items() if k!="policy")
        p.update(base)
        p["label"]="Random202" if p["policy"]=="Seed202" else p["policy"]
    # The second owner publishes the sixteen timing labels alongside its named controls.
    # Our Policies table and the critic's Named table keep timing in a separate file.
    named=list(policies)
    for operating_case in sorted({key(p,CASE) for p in paths}):
        n=6 if operating_case[0]=="validation" else 4
        for j,subset in enumerate(combinations(range(6),n),1):
            code="-".join("10" if t in subset else "0" for t in range(6))
            candidate=path_map[operating_case+(code,)]
            assert candidate["timing"]=="1"
            named.append(dict(**candidate,label=f"Timing{j:02d}"))
    assert len(named)==408
    for ours,name,keys in (
        (paths,"Accounts",PATH),(month_rows,"Months",PATH+("month",)),
        (named,"Named",CASE+("label",)),(rows("Scores.csv"),"Scores",("phase","month","role"))):
        file=f"reproduction/{name}.csv"
        matches.append(compare(ours,rows(file),keys,file))
    for our,name,keys in ((paths,"Paths",PATH),(policies,"Named",CASE+("policy",))):
        file=f"critic/{name}.csv"
        matches.append(compare(our,normalize_critic(rows(file)),keys,file))
    matches.append(compare_distributions(paths,policies))
    check_sets=[]
    choices=rows("Choices.csv")
    for phase in ("validation","later"):
        active=[c for c in choices if c["phase"]==phase]
        example={p["label"]:p["schedule"] for p in policies if p["phase"]==phase}
        for label,schedule in example.items():
            check_sets.append(dict(phase=phase,label=label,schedule=schedule))
        lists=[list(map(int,c["positive_ids"].split("-"))) if c["positive_ids"] else [0] for c in active]
        for i,seq in enumerate(product(*lists),1):
            check_sets.append(dict(phase=phase,label=f"Positive{i:03d}",schedule="-".join(map(str,seq))))
        for i,mask in enumerate(combinations(range(6),sum(int(r["active"]) for r in active)),1):
            seq="-".join("10" if t in mask else "0" for t in range(6))
            check_sets.append(dict(phase=phase,label=f"Timing{i:02d}",schedule=seq))
    matches.append(compare(check_sets,rows("reproduction/Schedules.csv"),("phase","label"),"reproduction/Schedules.csv"))
    assert len(check_sets)==388 and len(paths)==2214 and total==135855
    original=source["prior_match"]
    strict={"reviews":26280,"positions":3266,"months":216,"scores":144,"accounts":36}
    assert all(original[k if k=="accounts" else k.capitalize()]["rows"]==n for k,n in strict.items())
    primary=rows("Overview.csv")
    assert all(int(r["picking_effect"])==0 and int(r["active_months"])==4 for r in primary if r["phase"]=="later")
    assert all(int(r["skipping_effect"])==0 and int(r["active_months"])==6 for r in primary if r["phase"]=="validation")
    assert all(int(r["picker_net"])==int(r["picking_effect"])+int(r["skipping_effect"])+int(r["long_all_months_net"]) for r in primary)
    for d in rows("Attribution.csv"):
        assert int(d["delta"])==sum(int(d[f+"_delta"]) for f in ("shared","baseline_only","target_only"))
        if d["phase"]=="later" and d["comparison"]=="choice":
            assert d["same_ledger"]=="1" and int(d["shared_count"])==25
    assert not any(row["advance"] for row in load("Tests.json"))
    return dict(task="PIP-202",frozen_sources=len(load("Freeze.json")["sha256"]),prior=original,
                independent=matches,independent_fields=sum(m["fields"] for m in matches),
                path_accounts=len(paths),position_rows=total,purchase_identity_hashes=len(paths),
                scanned_aliases=len(check_sets),prior_account_scope="majors",later_matched_long_equals_picker=True,
                full_paths_with_gap=sum(r["complete"]!="True" for r in paths),
                selected_later_standard_growth=next(r for r in primary if key(r,CASE)==("later","Growth","standard")))


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in (["build"],["check"]):
        raise RuntimeError("Use Python 3.12 -I -S -B with build or check")
    result=verify()
    path=BASE/"Verification.json"
    result["utc"]=datetime.now(UTC).isoformat() if sys.argv[1]=="build" else load(path.name)["utc"]
    data=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if sys.argv[1]=="build":
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes()==data
    print(result["independent_fields"],"matched independent fields,",result["position_rows"],"replayed sale rows")
