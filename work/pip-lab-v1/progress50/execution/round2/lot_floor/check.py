"""Classify residual size refusals only. No rule, account, or sale computation."""
import csv, json, hashlib
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D, getcontext, ROUND_CEILING
from pathlib import Path

getcontext().prec = 48
root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_bytes())
nom = json.loads((root / "Nominated.json").read_bytes())
rules = root.parent / "teams/quantity_hold/Rules.json"
assert hashlib.sha256(rules.read_bytes()).hexdigest() == "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"
limits = json.loads(rules.read_bytes())
names = {"robustness/omit_jump", "costs/impulse"}
hour = 3600
epoch = lambda s: int(datetime.fromisoformat(s).timestamp())
end = epoch("2026-12-28T00:00Z")


def read(path, digest):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def selected(path, digest):
    for r in read(root / path, digest):
        if r["rule"] in names and r["micro"] in ("0", "200"):
            yield (r["rule"], r["span"], int(r["micro"])), r


picks, sales, needs = defaultdict(dict), defaultdict(dict), defaultdict(set)
for r in read(root / "Nominations.csv", nom["source"]):
    if r["rule"] in names:
        picks[r["rule"]][epoch(r["decision_utc"])] = r["symbol"]
for key, r in selected("Sales.csv", screen["trades"]):
    d = epoch(r["decision"])
    assert D(r["settled"]) >= D("6.20") and picks[key[0]][d] == r["symbol"]
    assert d not in sales[key]
    sales[key][d] = epoch(r["exit"])

miss = {}
for key, a in selected("Accounts.csv", screen["accounts"]):
    name, span, micro = key
    start = epoch(("2025" if span == "all" else "2026") + "-08-01T00:00Z")
    times = set(range(start, end, 6*hour))
    active = {d for d in times if picks[name][d]}
    sold = sales[key]
    busy = {t for d, e in sold.items() for t in range(d+6*hour, e+1, 6*hour)} & active
    late = {d for d in active-busy if d+25*hour >= end}
    assert sold.keys() <= active-busy-late and a["missing"] == a["unresolved"] == "0"
    failures = active-busy-late-sold.keys()
    for field, group in zip(("no_signal","busy","too_late","sales","size_fail"),
                            (times-active,busy,late,sold,failures)):
        assert len(group) == int(a[field])
    miss[key] = {(d,picks[name][d]) for d in failures}
    for d,s in miss[key]:
        needs[s].update((d-hour,d+hour))

bars = {}
for s, wanted in needs.items():
    for r in read(root.parent / "venue_public" / (s+".csv"), nom["archive"][s]):
        t = int(r["epoch"])
        if t in wanted:
            bars[s,t] = r


def refusal(s, ref, micro):
    r = {k:D(v) for k,v in limits[s].items()}
    tick, step = r["tick"], r["step"]
    p = (D(ref)*D("1.001")/tick).to_integral_value(rounding=ROUND_CEILING)*tick
    u = ((D(".62")-D(micro)/1000000)//(step*p*D("1.001")))*step
    if u*p < D(".42"):
        return "floor"
    if u < r["minimum"]:
        return "base_min"
    assert u <= r["maximum"] and u%step == 0
    stop = (p*D(".85")*D(".999")//tick)*tick
    for px in (p, stop):
        assert max(r["min_funds"],r["quote_min"]) <= u*px <= r["quote_max"]
    return None


assert len(miss) == 8
unique = {}
for (name,span,micro), events in miss.items():
    assert events == miss[name,span,0]
    counts = Counter()
    for d,s in events:
        where = "close"
        why = refusal(s,bars[s,d-hour]["close"],micro)
        if not why:
            where = "open"
            why = refusal(s,bars[s,d+hour]["open"],micro)
        assert why
        counts[where,why,s] += 1
        assert unique.setdefault((d,s),(where,why)) == (where,why)
    print(name,span,micro,len(events),sorted(counts.items()))
print("distinct decision/symbol pairs",len(unique),Counter(unique.values()))
