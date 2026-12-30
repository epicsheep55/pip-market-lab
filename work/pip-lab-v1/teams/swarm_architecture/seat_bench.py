"""Single-seat follow-up synthetic speed exercise with a held fixed review history."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from collections import Counter
import json
import time
from benchmark import require, results, encode, checksum, write, pins, HERE, RUNS
from screen import Quote, Market, Budget, screen
from preview import card
from invented import snapshot, NOW, WIDTHS, CASES
from seat import reserve

SEAL=HERE/"SeatSeal.json"
OUTPUT=HERE/"Seat.json"


def dependencies():
    return {**pins(), **{name:checksum((HERE/name).read_bytes()) for name in (
        "Novelty.md","novelty.py","reserved_bench.py","Bench.json","Shared.json",
        "Shared.md","one_pass.py","shared_bench.py","SharedSeal.json","Reserved.json","Seat.md","seat.py","seat_bench.py")}}


def verify(pin):
    b=SEAL.read_bytes()
    require(checksum(b)==pin and json.loads(b)["files"]==dependencies(),"method drift")


def coverage(groups,slots,rule):
    # Each replay starts with a clean memory. The 60 samples are generated in
    # memory. No source is contacted and there is no wall-clock waiting.
    providers={f"v{g}":Budget(slots) for g in range(groups)}
    catalog={(f"v{g}",f"p{i}"):Market(f"asset:{g}:{i}",f"group-{g}","USDT",100_000)
             for g in range(groups) for i in range(600//groups)}
    last={}
    seen=Counter()
    totals=Counter()
    statuses=Counter()
    counts=[]
    digests=[]
    for turn in range(60):
        now=NOW+turn*60
        quotes=[Quote(v,p,now,10000,10001,1000000,1000000,2*10**12-int(p[1:]))
                for v,p in catalog]
        args=dict(quotes=quotes,catalog=catalog,providers=providers,now=now,
                  last={} if rule=="lost" else last,turn=turn)
        if rule=="reserve":
            got,status=reserve(**args)
            statuses[status]+=1
        else:
            got=screen(**args)
        card(got,now,now,"invented")
        require(got["counts"]["selected"]==12,"shortlist width")
        digests.append(checksum(encode(got["shortlist"])))
        for p in got["shortlist"]:
            asset=p["asset"]
            if rule!="lost":
                require(asset not in last or now-last[asset]>=300,"repeated early")
            last[asset]=now
            seen[asset]+=1
            totals[p["venue"]]+=1
        counts.append(len(seen))
    require(all(v==slots*60 for v in totals.values()),"capacity")
    expected=12 if rule=="lost" else (115 if rule=="reserve" else 60)
    require(len(seen)==expected,"coverage surprise")
    return dict(groups=groups,per_source=slots,rule=rule,unique=len(seen),
                selected=sum(seen.values()),peak_repeats=max(seen.values()),statuses=dict(statuses),
                distinct_by_pass=counts,by_provider=dict(totals),shortlists=digests)


def speed(size,case,prior=None):
    data=snapshot(size,case)
    hold=set()
    for i in range(RUNS):
        picked=screen(**data,turn=i)
        hold.update(p["asset"] for p in picked["shortlist"])
    data["last"]={**data["last"],**{k:NOW-301 for k in sorted(hold)}}
    if prior is None:
        t=time.perf_counter_ns()
        reserve(**data,turn=0)
        warm=time.perf_counter_ns()-t
        samples=[]
    else:
        warm=prior["initial_ns"]
        samples=prior["samples_ns"]
    require(type(warm)is int and warm>0,"initial timing")
    statuses=Counter()
    digests=[]
    for turn in range(RUNS):
        t=time.perf_counter_ns()
        got,status=reserve(**data,turn=turn)
        elapsed=time.perf_counter_ns()-t
        if prior is None:
            samples.append(elapsed)
        card(got,NOW,NOW,"invented")
        require(got["counts"]["selected"]==12,"coverage")
        statuses[status]+=1
        digests.append(checksum(encode(got)))
    stats=results(samples)
    print(case,size,round(stats["p95"]/1e6,3),stats["within_second"],dict(statuses),flush=True)
    return dict(rows=size,case=case,prior_names=len(hold),initial_ns=warm,
                samples_ns=samples,summary_ns=stats,decision_sha256=digests,statuses=dict(statuses))


def exercise(pin,prior=None):
    verify(pin)
    groups=[coverage(12//n,n,rule) for n in (2,1) for rule in ("lost","standard","reserve")]
    print("distinct", [r["unique"] for r in groups],flush=True)
    records=[]
    for size in WIDTHS:
        for case in CASES:
            item=None if prior is None else prior["records"][len(records)]
            records.append(speed(size,case,item))
    verify(pin)
    return dict(synthetic=True,seal=pin,coverage=groups,records=records)


if __name__=="__main__":
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12),"Python 3.12 -B -I -S")
    args=sys.argv[1:]
    if args==["seal"]:
        print("seal",write(SEAL,dict(at_ns=time.time_ns(),files=dependencies())))
    elif len(args)==2 and args[0]=="run":
        require(not OUTPUT.exists(),"retained observation")
        print("receipt",write(OUTPUT,exercise(args[1])))
    elif len(args)==2 and args[0]=="check":
        raw=OUTPUT.read_bytes()
        require(checksum(raw)==args[1],"receipt")
        saved=json.loads(raw)
        require(raw==encode(exercise(saved["seal"],saved)),"repeat")
        print("verified")
    else:
        raise SystemExit("seal | run <seal> | check <receipt>")

