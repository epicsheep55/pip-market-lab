"""Independent public research probe. Hand-derived synthetic rows. No project imports.
Checks the inspected branch signatures and compares a first-seen tie with rejection.
The control is illustrative. It does not patch or validate a running reader.
"""
from pathlib import Path
from itertools import permutations
from decimal import Decimal as D
from collections import Counter
import hashlib, json

BASE = Path(__file__).resolve().parents[2] / "pip-resilience"
files = {
    "data/spot_public.py": ("spot.at > found[symbol].at", "bid * bid_qty"),
    "core/spot_research.py": ("current = (s.at, s.price, s.bid, s.ask)", "if duplicate[s.symbol] == 1:", "MARK_COST = .002"),
    "agents/spot_panel.py": ("weakest >= side", "side = rules.side / 5", "yes >= 10 and not vetoes and not waiting"),
}
checks = {}
for name, anchors in files.items():
    path=BASE/name
    assert path.resolve()==path
    raw=path.read_bytes()
    assert all(x in raw.decode("utf-8") for x in anchors)
    checks[name]=hashlib.sha256(raw).hexdigest()

def first(packet):
    # Conditions for one matching symbol among individually valid rows.
    return max(packet, key=lambda x:x[0])

def guarded(packet):
    newest=max(x[0] for x in packet)
    distinct={x for x in packet if x[0]==newest}
    return distinct.pop() if len(distinct)==1 else None

def result(row):
    if row is None: return "quarantine"
    # Fixed hypothetical earlier offer 100, units are percentage points.
    return str(row[1]*D("0.998")-100)

def probe(seq):
    out={}
    for f in (first,guarded):
        out[f.__name__]=dict(Counter(result(f(p)) for p in permutations(seq)))
    return out

older=(919,100)
a,b=(920,99),(920,101)
newer=(921,102)
report=dict(source_sha256=checks,source_note="Static signatures only. Calculations are synthetic, independent of the reader and runtime.")
cases={"conflict":[a,b],"conflict_with_older":[older,a,b],"exact_copy":[a,a],"resolved_by_strictly_newer":[a,b,newer]}
report["latest_tie_demo"]={k:probe(c) for k,c in cases.items()}
assert probe([a,b])=={"first":{"-1.198":1,"0.798":1},"guarded":{"quarantine":2}}
assert probe([older,a,b])["guarded"]=={"quarantine":6}
assert probe([a,a])["guarded"]=={"-1.198":2}
assert probe([a,b,newer])["guarded"]=={"1.796":6}

# Two different clean 12-check majors fixtures. All other ten votes pass.
def screen(low_side,volume):
    veto=low_side<1000 or volume<5_000_000
    yes=12-int(veto)-int(low_side<5000)-int(volume<25_000_000)
    return dict(depth=str(low_side),volume=volume,yes=yes,liquidity_veto=veto,passed=yes>=10 and not veto)
depth=[screen(D("99.99")*D(n),30_000_000) for n in ("10.01","10")]
turnover=[screen(6000,v) for v in (5_000_000,4_999_999)]
for cases in (depth,turnover):
    assert [(v["yes"],v["passed"]) for v in cases]==[(11,True),(10,False)]
report["major_depth"]=depth
report["major_turnover"]=turnover
report["same_time_cross_packet"]={"prior":[920,100,99.99,100.01],"revised":[920,100,99.99,100.01],
    "omitted_fields":"Changed depth or volume invisible to the time, last, bid and ask comparison. Guard normalized decision and measurement fields at both ingestion stages."}
report["contributor_review"]={"cutoff":"First duplicate hides the second tie before panel validation.",
     "veto":"Both a one-unit turnover change and a 0.01-unit bid size revision can reverse LIQUIDITY_DATA.",
     "concurrency":"A cue can be irreversibly marked with either sign based on row order.",
     "forecast":"Conflicting historical prices and out-of-order points return missing momentum. That check is downstream of ingestion."}
print(json.dumps(report,indent=2,sort_keys=True))
