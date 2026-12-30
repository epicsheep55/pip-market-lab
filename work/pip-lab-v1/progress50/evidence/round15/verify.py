"""Read-only checks of full-cap selections, independent timing summaries and peer membership."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
CALC = HERE / "calculator"
CHOSEN = BASE / "support/Sales.csv"
PRIOR = HERE.parent / "round7/calculator/Sales.csv"
CONTROL = BASE / "timing/Opportunities.csv"
DATES = {
    "early": ("2024-07-08", "2025-07-25"),
    "later": ("2025-08-01", "2026-12-28"),
    "recent": ("2026-08-01", "2026-12-28"),
}
FEES = ("0","200")
GROUPS = ("all","zec","other")
PINS = {
    BASE / "timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
    CHOSEN: "e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33",
    PRIOR: "ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    CONTROL: "08a4f1993ead3b8ef884fb821a061ad7004e2c7fb96d2814a102c996a65b8334",
}
getcontext().prec = 75


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def key(r):
    return r["period"],r["micro"],r["decision"],r["symbol"]


def venue(k):
    p,f,t,s = k
    return ("early" if p == "early" else "later", f, t, s)


def same_trade(x,y,fields):
    assert all(x[k]==y[k] for k in ("entry","exit","reason"))
    assert all(D(x[k])==D(y[k]) for k in ("units","buy","sell","debit","credit","net",*fields))


def selected():
    for path,pin in PINS.items():
        assert digest(path) == pin, path
    def table(file):
        rows = [r for r in read(file) if r["strategy"]=="plurality" and r["micro"] in FEES]
        index = {key(r):r for r in rows}
        assert len(index) == len(rows) == 907
        return index
    actual, independent = table(CHOSEN), table(PRIOR)
    assert actual.keys() == independent.keys()
    unique = {}
    balances = defaultdict(lambda:D(8))
    lowest = D(8)
    for k,s in actual.items():
        same_trade(s,independent[k],("settled",))
        if venue(k) in unique:
            same_trade(s,unique[venue(k)],("gross",))
        unique[venue(k)] = s
        current = balances[k[:2]]
        lowest = min(lowest,current)
        assert current / 10 >= D(".62") >= D(s["debit"])
        balances[k[:2]] += D(s["net"])
        assert balances[k[:2]] == D(s["settled"])
    assert len(unique)==821 and set(balances)==set(product(DATES,FEES))
    print("907 selected sales, 821 distinct venue/charge/decision/coin records, lowest prior cash",lowest)
    return actual


def clocks():
    allowed = defaultdict(set)
    for p,(a,b) in DATES.items():
        t = datetime.fromisoformat(a)
        while t + timedelta(hours=25) < datetime.fromisoformat(b):
            allowed[p,t.strftime("%Y-%m"),t.strftime("%H")].add(t.strftime("%Y-%m-%dT%H:%MZ"))
            t += timedelta(hours=6)
    return allowed


def check_pairs(actual):
    cases = {}
    for r in read(CONTROL):
        k = (r["venue"],r["micro"],r["decision"],r["symbol"])
        assert k not in cases and r["status"] in ("ok","close","open")
        cases[k] = r
    dates = clocks()
    sizes = defaultdict(list)
    seen = set()
    needed = set()
    for r in read(CALC/"Pairs.csv"):
        k = key(r)
        p,fee,t,sym = k
        assert k not in seen and k in actual
        seen.add(k)
        original = cases[venue(k)]
        assert original["status"] == "ok"
        same_trade(actual[k],original,("gross",))
        assert D(r["net"]) == D(actual[k]["net"])
        eligible = dates[p,t[:7],t[11:13]]
        assert t in eligible
        candidates = {dt:venue((p,fee,dt,sym)) for dt in eligible}
        needed.update(candidates.values())
        statuses = Counter(cases[c]["status"] for c in candidates.values())
        assert statuses["close"] == int(r["close_rejects"])
        assert statuses["open"] == int(r["open_rejects"])
        peers = sorted(dt for dt,c in candidates.items() if dt != t and cases[c]["status"]=="ok")
        assert "|".join(peers) == r["peer_dates"] and len(peers) == int(r["peers"])
        if peers:
            total = sum(D(cases[candidates[m]]["net"]) for m in peers)
            assert abs(D(r["peer_mean"])*len(peers) - total) < D("1e-44")
            assert abs(D(r["difference"]) + D(r["peer_mean"]) - D(r["net"])) < D("1e-44")
        else:
            assert not r["peer_mean"] and not r["difference"]
        for group in ("all", "zec" if sym == "ZEC" else "other"):
            sizes[p,fee,group].append(r)
    assert seen == actual.keys()
    assert len(needed) == 16986 and needed == cases.keys()
    print("Matched all actual dates and required shared calendar records",len(needed),"of",len(cases))
    return sizes


def check_groups(sizes):
    raw = list(read(CALC/"Summary.csv"))
    data = {(r["period"],r["micro"],r["group"]):r for r in raw}
    frequencies = list(read(CALC/"PeerCounts.csv"))
    histogram = {(r["period"],r["micro"],r["group"],int(r["peers"])):int(r["selections"])
                 for r in frequencies}
    assert len(histogram)==len(frequencies)==18*31
    assert len(raw) == len(data) == 18 and set(data)==set(sizes)==set(product(DATES,FEES,GROUPS))
    for k,items in sizes.items():
        r = data[k]
        counts = Counter(int(a["peers"]) for a in items)
        assert all(histogram[*k,num] == counts[num] for num in range(31))
        assert int(r["selections"]) == len(items) == int(r["paired"]) + int(r["unpaired"])
        assert counts[0] == int(r["unpaired"]) and counts[1] == int(r["one_peer"])
        assert min(counts) == int(r["min_peers"])
        assert sum(int(a["peers"]) for a in items) == int(r["peers"])
        assert sum(D(a["net"]) for a in items) == D(r["net"])
        pairs = [a for a in items if a["difference"]]
        assert len(pairs) == int(r["paired"])
        assert int(r["positive"]) == sum(D(a["difference"]) > 0 for a in pairs)
        if not pairs:
            continue
        sorted_values = sorted(D(a["difference"]) for a in pairs)
        n = len(pairs)
        midpoint = (sorted_values[(n-1)//2] + sorted_values[n//2])/2
        assert abs(midpoint-D(r["median"])) < D("1e-44")
        total = sum(sorted_values)
        assert abs(n*D(r["mean"]) - total) < D("1e-43")
        best = min(pairs,key=lambda a:(-D(a["difference"]),a["decision"]))
        months = Counter()
        for a in pairs:
            months[a["decision"][:7]] += D(a["difference"])
        top = min(months,key=lambda m:(-months[m],m))
        if D(best["difference"]) > 0:
            assert best["decision"] == r["best_decision"]
            if n>1:
                assert abs((n-1)*D(r["no_best"]) + D(best["difference"]) - total) < D("1e-43")
            else:
                assert not r["no_best"]
        else:
            assert not r["best_decision"] and r["mean"] == r["no_best"]
        if months[top] > 0:
            assert r["best_month"] == top
            removed = sum(a["decision"][:7] == top for a in pairs)
            assert removed == int(r["removed_month_count"])
            if n>removed:
                assert abs((n-removed)*D(r["no_month"]) + months[top] - total) < D("1e-43")
            else:
                assert not r["no_month"]
        else:
            assert not r["best_month"] and int(r["removed_month_count"]) == 0 and r["mean"] == r["no_month"]
        print(*k, r["paired"],r["peers"],r["positive"],*(format(D(r[m]),".8f") if r[m] else "-"
              for m in ("mean","no_best","no_month","net")))
    print("18 groups verified in dollars")
    return data


def check_evidence(data):
    assert digest(CALC/"Receipt.json") == "b40f9af7516f44adc5a95a89985266567fa6c255588642fc89692e70fe10df43"
    meta = json.loads((CALC/"Receipt.json").read_bytes())
    assert meta["shared_book_sha256"] == PINS[CONTROL]
    for field in ("code","outputs"):
        for name, pin in meta[field].items():
            assert digest(CALC/name) == pin, name
    assert meta["precision_digits"] >= 15
    assert meta["opportunity_rows"] == meta["required_rows"] == 16986
    assert meta["selections"] == 907 and meta["selected_dates_after_restart_deduplication"] == 821
    assert meta["groups"] == 18
    assert meta["spot_bars"] == 416 and meta["unpaired"] == 0
    spots = list(read(CALC/"Spot.csv"))
    assert len(spots) == meta["spot_checks"] and all(r["verified"]=="1" for r in spots)
    sample = {(r["venue"],r["micro"],r["category"],r["edge"]) for r in spots}
    assert sample==set(product(("early","later"),FEES,("time","stop","close","open"),("first","last")))
    full_passes, restart_warnings = [],[]
    for p,f in product(DATES,FEES):
        all_row = data[p,f,"all"]
        positive = D(all_row["mean"]) > 0 and int(all_row["unpaired"]) == 0
        if p=="recent":
            restart_warnings.append(not positive or D(all_row["net"])<=0)
        else:
            full_passes.append(positive and D(data[p,f,"other"]["mean"])>0 and
                               D(all_row["no_best"])>0 and D(all_row["no_month"])>0)
    assert meta["full_timing_hurdles"] == all(full_passes)
    assert meta["recent_warning"] == any(restart_warnings)
    print("Verified recorded sample strata",len(spots), "full verdict",all(full_passes),
          "restart warning",any(restart_warnings))
    for name in ("Summary.csv","Pairs.csv","Receipt.json"):
        print(name,digest(CALC/name))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    check_evidence(check_groups(check_pairs(selected())))
