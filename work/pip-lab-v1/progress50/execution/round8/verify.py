"""PIP-310. Calendar upper bound using only the local completed sale tables."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from itertools import product
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode):
    raise RuntimeError("Use Python 3.12 -B")
root = Path(__file__).resolve().parents[2]
support = root / "support"
hour = timedelta(hours=1)


def checked(p, digest):
    with p.open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest() == digest, p.name
    return p


def rows(p, digest):
    with checked(p,digest).open(encoding="ascii",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def stamp(s):
    t = datetime.strptime(s,"%Y-%m-%dT%H:00Z").replace(tzinfo=UTC)
    assert t.strftime("%Y-%m-%dT%H:00Z") == s
    return t


# Enumerate all hypothetical hours instead of testing the ledger's day numbers.
available = {datetime(y,m,1,h,tzinfo=UTC)
             for y,m,h in product(range(2024,2027),range(1,13),range(24))}
assert len(available) == 864
def match(a,b):
    return a in available and b in available


control = stamp("2024-12-01T13:00Z")
assert match(control,control) and match(control,control+10*hour)  # two possible early stops
assert not match(control,control+11*hour) and not match(control,control+24*hour)

aligned = json.loads((support/"Agreement.json").read_bytes())
assert aligned["aligned"]
pins = json.loads(checked(support/"Receipt.json",aligned["ledger"]).read_bytes())["files"]
periods = {"early": ("2024-07-08","2025-07-25"), "later": ("2025-08-01","2026-12-28"),
           "recent": ("2026-08-01","2026-12-28")}
cases = list(product(periods,("weekly","confirmed","plurality"),("0","200")))
def key(r):
    return r["period"], r["strategy"],r["micro"]

accounts = {key(r):r for r in rows(support/"Accounts.csv",pins["Accounts.csv"]) if key(r) in cases}
assert len(accounts) == len(cases) == 18
selected = defaultdict(list)
for r in rows(support/"Sales.csv",pins["Sales.csv"]):
    k = key(r)
    if k in accounts:
        selected[k].append(r)

# Check every original weekly interval and quantity in both charge settings.
weekly = defaultdict(list)
transfer = json.loads((root/"transfer/Receipt.json").read_bytes())["files"]["Sales.csv"]
later = json.loads((root/"Screen.json").read_bytes())["trades"]
def signature(r):
    return (*(r[x] for x in ("decision","symbol","entry","exit","reason")),
            Decimal(r.get("units",r.get("quantity"))))

for p, digest in ((root/"transfer/Sales.csv",transfer),(root/"Sales.csv",later)):
    for r in rows(p,digest):
        name = r.get("period",r.get("span"))
        if r["rule"] == "robustness/omit_jump" and name in ("early","all","recent") and r["micro"] in ("0","200"):
            weekly["later" if name == "all" else name,"weekly",r["micro"]].append(signature(r))
assert len(weekly) == 6
assert all(v == list(map(signature,selected[k])) for k,v in weekly.items())

intervals, sized, stops = set(),set(),set()
print("period method micro rows entry_on_first sale_on_first both stops")
for k in cases:
    a = accounts[k]
    start, end = (stamp(x+"T00:00Z") for x in periods[k[0]])
    last = start-hour
    buys = sales = paired = short = 0
    for r in selected[k]:
        d,s,x,y,reason,qty = signature(r)
        d,x,y = map(stamp,(d,x,y))
        assert qty > 0 and last < d and d.hour%6 == 0
        assert start <= d < x <= y < end and x == d+hour and y <= x+24*hour
        assert reason == ("time" if y == x+24*hour else "stop")
        last = y
        intervals.add((s,x,y))
        sized.add((s,x,y,qty))
        buys += x in available
        sales += y in available
        paired += match(x,y)
        if reason == "stop":
            short += 1
            stops.add((s,x,y))
    assert a["missing"] == a["unresolved"] == "0"
    assert len(selected[k]) == int(a["sales"]) and short == int(a["stops"])
    print(*k,len(selected[k]),buys,sales,paired,short)
    assert paired == 0

assert (sum(map(len,selected.values())),len(intervals),len(sized),len(stops)) == (1915,630,825,5)
assert sum(x in available for _,x,y in intervals) == 21
assert sum(y in available for _,x,y in intervals) == 15
assert all(x not in available and y not in available for _,x,y in stops)
for s,x,y in sorted(stops,key=lambda t:t[1]):
    print("stop",s,x.isoformat(),y.isoformat())
print("Distinct asset intervals",len(intervals),"including quantity",len(sized),"matched",0)
