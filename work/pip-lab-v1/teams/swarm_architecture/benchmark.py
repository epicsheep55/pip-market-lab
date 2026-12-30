"""One manually invoked local CPU experiment; synthetic records only."""
from pathlib import Path
import hashlib
import json
import math
import random
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from invented import snapshot, WIDTHS, CASES, NOW
from screen import screen
from preview import card

PINS = ("Plan.md", "screen.py", "invented.py", "preview.py", "tests.py","benchmark.py")
SEAL = HERE/"BenchmarkSeal.json"
RECEIPT = HERE/"Bench.json"
RUNS = 21
BUDGET_NS = 1_000_000_000


def require(ok, text):
    if not ok:
        raise ValueError(text)


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode("ascii")


def write(path, obj):
    body=encode(obj)
    with path.open("xb") as f:
        f.write(body)
    require(path.read_bytes()==body,"changed")
    return checksum(body)


def pins():
    return {p:checksum((HERE/p).read_bytes()) for p in PINS}


def lock(pin):
    raw=SEAL.read_bytes()
    require(checksum(raw)==pin,"wrong method pin")
    obj=json.loads(raw)
    require(raw==encode(obj) and obj["files"]==pins() and obj["at_ns"]<=time.time_ns(),"changed method")


def results(samples):
    require(len(samples)==RUNS and all(type(n)is int and n>0 for n in samples),"timing data")
    ordered=sorted(samples)
    p95=ordered[math.ceil(.95*RUNS)-1]
    return dict(median=ordered[RUNS//2],p95=p95,maximum=ordered[-1],within_second=p95<BUDGET_NS)


def run(size,case,prior):
    data=snapshot(size,case)
    if prior is None:
        t0=time.perf_counter_ns()
        first=screen(**data,turn=0)
        cold=time.perf_counter_ns()-t0
        samples=[]
    else:
        cold=prior["cold_ns"]
        first=screen(**data,turn=0)
        samples=prior["samples_ns"]
    require(type(cold)is int and cold>0,"initial timing")
    digests=[]
    for turn in range(RUNS):
        t0=time.perf_counter_ns()
        got=screen(**data,turn=turn)
        delta=time.perf_counter_ns()-t0
        if prior is None:
            samples.append(delta)
        require(got["research_only"] and got["counts"]["input"]==size,"input or scope")
        require(got["counts"]["selected"]==12,"synthetic reservations")
        if turn == 0:
            require(got==first,"first selection")
        card(got, NOW, NOW, "invented")
        digests.append(checksum(encode(got)))
    public=card(first,NOW,NOW,"invented")
    random.Random(234).shuffle(data["quotes"])
    require(first==screen(**data, turn=0),"permutation")
    return dict(rows=size,case=case,first=public,cold_ns=cold,
                samples_ns=samples,summary_ns=results(samples),decision_sha256=digests)


def exercise(pin,existing=None):
    lock(pin)
    records=[]
    for size in WIDTHS:
        for case in CASES:
            row=run(size,case,None if existing is None else existing[len(records)])
            t=row["summary_ns"]
            print(case,size, "p95_ms",round(t["p95"]/1e6,3),"within_second",t["within_second"],
                  "waiting",row["first"]["counts"]["waiting"],flush=True)
            records.append(row)
    lock(pin)
    return records


if __name__=="__main__":
    require(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site and
            sys.version_info[:2]==(3,12) and __debug__,"isolated Python 3.12 required")
    args=sys.argv[1:]
    if args==["seal"]:
        print("seal",write(SEAL,dict(at_ns=time.time_ns(),files=pins())))
    elif len(args)==2 and args[0]=="run":
        require(not RECEIPT.exists(),"benchmark retained")
        ledger=dict(seal=args[1],version=list(sys.version_info[:3]),clock="perf_counter_ns",
                    at_ns=time.time_ns(),samples_per_case=RUNS,threshold_ns=BUDGET_NS,synthetic=True)
        ledger["records"]=exercise(args[1])
        print("receipt",write(RECEIPT,ledger))
    elif len(args)==2 and args[0]=="check":
        raw=RECEIPT.read_bytes()
        require(checksum(raw)==args[1],"receipt pin")
        ledger=json.loads(raw)
        require(raw==encode(ledger) and ledger["synthetic"] is True,"format")
        require(ledger["threshold_ns"]==BUDGET_NS and ledger["samples_per_case"]==RUNS,"threshold")
        require(exercise(ledger["seal"],ledger["records"])==ledger["records"],"reconstruction")
        print("verified",len(ledger["records"]),RUNS)
    else:
        raise SystemExit("use seal | run <seal> | check <receipt>")
