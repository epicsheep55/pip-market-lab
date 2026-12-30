"""PIP-464. Audit actual crossed reuse by appointment and ticket, without an account replay."""
from collections import Counter
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ORIGINAL = HERE.parents[2]/"relay128/ideas"
INVENTORY = "4f910382c496caa1c0d597c2955514cd025fab527a6c1f4571380548c83f8f4d"
SCHEDULE = "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"
USES = "window signal execution micro decision symbol cap hours status origin".split()
SALES = ("window signal execution micro decision symbol entry exit reason units buy sell "
         "debit credit net gross settled cap hours").split()
IDS = ("window","signal","execution","micro","decision")
CASES = {(w,s,e,m) for w,s,e,m in product(("full","restart"),("kucoin","binance"),
                                           ("kucoin","binance"),("0","200")) if s!=e}
ORIGINS = ("original","cross_new","cross_repeated")
STATES = ("ok","close","open")


def evaluation(r):
    return (r["execution"],r["micro"],r["decision"],r["symbol"],D(r["cap"]),int(r["hours"]))


def ticket(r):
    # The owner window and running settled cash can differ between two uses.
    return (r["entry"], r["exit"], r["reason"],
            *(D(r[col]) for col in ("units","buy","sell","debit","credit","net","gross")))


def identifier(r):
    return tuple(r[f] for f in IDS)


def examine(uses, sales, original, signals, required=CASES):
    purchased = {}
    for r in sales:
        if r["signal"] == r["execution"]:
            continue
        ix = identifier(r)
        assert ix not in purchased and ix[:4] in required, ix
        purchased[ix] = r
    seen, cross, last, started = set(), {}, {}, set()
    totals = Counter()
    by_case = {}
    for row in uses:
        if row["signal"] == row["execution"]:
            continue
        ix = identifier(row)
        w,s,e,m,t = ix
        case = ix[:4]
        assert case in required and ix not in seen and t > last.get(case,""), ix
        seen.add(ix)
        last[case] = t
        if w == "restart":
            started.add((s,e,m))
        else:
            assert (s,e,m) not in started, ix
        key = evaluation(row)
        assert signals[s,t] == (row["symbol"],key[-1]), ix
        assert key[-1] in (24,72) and 0 < key[-2] <= D(".62"), ix
        status = row["status"]
        assert status in STATES, ix
        sale = purchased.pop(ix,None)
        assert (sale is not None) == (status=="ok"), ix
        if sale is not None:
            assert evaluation(sale) == key, ix
        actual = (status,ticket(sale) if sale else None)
        if key in original:
            saved = original[key]
            origin = "original"
            assert actual == (saved["status"],ticket(saved) if saved["status"]=="ok" else None), ix
        elif key in cross:
            origin = "cross_repeated"
            assert actual == cross[key], ix
        else:
            origin = "cross_new"
            cross[key] = actual
        assert origin == row["origin"], (ix, origin, row["origin"])
        bucket = by_case.setdefault(case,Counter())
        bucket[origin] += 1
        bucket[status] += 1
        totals[origin,status] += 1
    assert not purchased and by_case.keys()==required
    assert len(cross)==sum(totals["cross_new",q] for q in STATES)
    return {
        "uses":len(seen),
        "by_origin":{o:{q:totals[o,q] for q in STATES} for o in ORIGINS},
        "by_case":{"|".join(k):{field:counts[field] for field in ORIGINS+STATES}
                   for k, counts in sorted(by_case.items())},
    }


def fixture():
    """A 24h cache hit cannot serve a 72h appointment with the same other five fields."""
    t = "2026-08-04T00:00Z"
    case = ("full","kucoin","binance","0")
    row = dict(zip(IDS,(*case,t),strict=True),symbol="BNB",cap="0.62",hours="72",
               status="ok",origin="cross_new")
    sold = dict(row, entry="2026-08-04T01:00Z",exit="2026-08-07T01:00Z",reason="time",
                units="1",buy=".5",sell=".55",debit=".5005",credit=".54945",
                net=".04895",gross=".052",settled="8.04895")
    old = dict(sold,hours="24",exit="2026-08-05T01:00Z",settled="9.04895")
    cache = {evaluation(old):old}
    signals = {("kucoin",t):("BNB",72)}
    assert evaluation(row)[:-1]==evaluation(old)[:-1] and evaluation(row) not in cache
    out = examine([row],[sold],cache,signals,{case})
    assert out["by_origin"]["cross_new"]["ok"] == 1
    # Same ticket with another running balance is legitimate.
    valid = dict(row,origin="original")
    exact = {evaluation(sold):dict(sold,settled="9.04895")}
    examine([valid],[sold],exact,signals,{case})
    repeated = dict(row,window="restart",origin="cross_repeated")
    copied = dict(sold,window="restart",settled="8.04895")
    both = {case,identifier(repeated)[:4]}
    examine([row,repeated],[sold,copied],cache,signals,both)
    for u,v,c,ids in (([valid],[sold],cache,{case}),
                      ([valid],[dict(sold,units="2")],exact,{case}),
                      ([row,repeated],[sold,dict(copied,credit=".549")],cache,both)):
        try:
            examine(u,v,c,signals,ids)
        except AssertionError:
            continue
        raise AssertionError("Invalid reuse accepted")
    return "wrong clock, changed units and altered repeat rejected, independent settled cash allowed"


def audit():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    source = HERE/"inventory.py"
    assert sha256(source.read_bytes()).hexdigest() == INVENTORY
    cache = run_path(str(source))["inventory"]()
    data = (ORIGINAL/"breadth/Schedule.csv").read_bytes()
    assert sha256(data).hexdigest() == SCHEDULE
    signals = {(r["feed"],r["decision"]):(r["symbol"],int(r["hours"]))
               for r in csv.DictReader(StringIO(data.decode("ascii"))) if r["symbol"]}
    pins = {"inventory.py":INVENTORY,"PIP440Schedule":SCHEDULE}
    def load(name,header):
        content = (ROOT/name).read_bytes()
        pins[name] = sha256(content).hexdigest()
        reader = csv.DictReader(StringIO(content.decode("ascii")))
        assert sorted(reader.fieldnames)==sorted(header)
        return reader
    result = examine(load("Uses.csv",USES),load("Sales.csv",SALES),cache,signals)
    return dict(inputs=pins,synthetic=fixture(),**result)


def verify():
    if json.loads((HERE/"CrossReuse.json").read_bytes()) != audit():
        raise ValueError("Crossed reuse summary mismatch")
    print("Verified eight crossed cases and all reuse classifications.")


if __name__=="__main__":
    if sys.argv[1:]==["--test"]:
        print(fixture())
    elif sys.argv[1:]==["--report"]:
        print(json.dumps(audit(),indent=2,sort_keys=True))
    elif len(sys.argv)==1:
        verify()
    else:
        raise SystemExit("Use --test, --report or no arguments")
