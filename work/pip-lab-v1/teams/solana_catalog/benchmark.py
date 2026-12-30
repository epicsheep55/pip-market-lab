"""Reproducible invented-row workload. Does not use any public service."""
from pathlib import Path
import unittest.mock as mock
import sys
from statistics import median
from time import perf_counter_ns
sys.path.insert(0,str(Path(__file__).resolve().parent))
import tests as t
import visit as v

def cases():
    a=[t.pool(i) for i in range(1000)]
    b=[t.pool(i) for i in range(300)]
    b.extend(t.pool(1000+i,base=i) for i in range(300,600))
    b.extend(t.pool(1000+i) for i in range(600,1000))
    for r in b[600:700]:
        r["tvl"]=9999
    for r in b[700:800]:
        r["timestamp"]=t.T0-121000
    for r in b[800:850]:
        r["mint1"]["symbol"]="bad?"
    for r in a+b:
        # Additional 1,500 bytes per row exercise ignored fields in JSON parsing.
        r["invented"]="."*1500
    return [t.pack(1,a),t.pack(2,b,None)]

def benchmark():
    bodies=cases()
    expected={"duplicate_pool":600,"low_tvl":100,"time_stale":100,"symbol":50}
    timings=[]
    digest=None
    with mock.patch("socket.getaddrinfo",side_effect=AssertionError("network forbidden")) as request:
        for i in range(9):
            feed=t.Feed(bodies)
            start=perf_counter_ns()
            result=feed.trial()
            elapsed=perf_counter_ns()-start
            v.require(result["status"]=="two_pages" and result["excluded"]==expected,"unexpected_exclusion")
            v.require(result["rows"]==2000 and result["eligible_pools"]==1150 and
                      result["unique_bases"]==850 and result["other_pools_for_same_base"]==300,"counts")
            v.require(result["approved"]==0 and len(result["shortlist"])==20,"scope")
            current=v.digest(v.enc(result))
            if digest is None:digest=current
            v.require(current==digest,"mismatch")
            timings.append(elapsed)
    request.assert_not_called()
    proof=dict(scope="offline synthetic fixture only. Simulated network and spacing excluded.",
        rows=2000,eligible_pools=1150,unique_bases=850,shortlisted=20,exclusions=expected,
        calls=0,attempted_swaps=0,bytes=sum(map(len,bodies)),iterations=len(timings),
        values_sha256=digest,python=sys.version.split(" ")[0],
        files={n:v.digest(v.material(v.HERE/n)) for n in ("benchmark.py","tests.py","visit.py","screen.py")})
    return dict(proof=proof,elapsed_ns=timings,median_ms=round(median(timings)/1e6,3))

if __name__=="__main__":
    v.require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
              and sys.version_info[:2]==(3,12),"python")
    result=benchmark()
    if sys.argv[1:]==["save"]:
        print(v.create("Generated.json",result))
    else:
        v.require(sys.argv[1:]==["check"],"usage")
        expected=v.untrusted(v.material(v.HERE/"Generated.json"))
        v.require(result["proof"]==expected["proof"],"changed")
    print("local only",result["proof"]["iterations"],result["proof"]["bytes"],"median milliseconds",result["median_ms"])
