"""One disputed signal, no new source or prices. Python 3.12 -I -S -B."""
from pathlib import Path
import sys, csv, json, hashlib, io
OUT = Path(__file__).resolve().parent
PRIOR = OUT.parent
LAB = PRIOR.parents[1]
H = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
receipt = json.loads((PRIOR/"Receipt.json").read_bytes())
for fn, key in receipt["files"].items():
    assert H(LAB/fn) == key
for fn, key in receipt["outputs"].items():
    assert H(PRIOR/fn) == key
sys.path.insert(0, str(LAB/"teams/company_only"))
import study as base
assert __debug__ and sys.version_info[:2] == (3,12)
names, spans, _ = base.history()
rosters = base.readcsv(PRIOR/"Signals.csv")
prior = {(r["strategy"],r["cost"],r["start"],int(r["months"])):r for r in base.readcsv(PRIOR/"Accounts.csv")}
rows, variants = [], []
for sample, ref in (("original","original_cash"),("filtered","cash")):
    paths = {int(r["year"]):dict.fromkeys(r[sample].split("+"),.2) for r in rosters}
    subset = set(names)
    if sample == "filtered":
        subset -= set(rosters[1]["dropped_from_eligible"].split("+"))
    rank, info = base.order(spans[12:25], subset)
    assert info["signal"] == "2016-12-30" and rank[:5] == list(paths[2017]) and "DHR" in rank[:5]
    pct = lambda name: 100*(spans[24][-1][1][name]/spans[12][-1][1][name]-1)
    dhr_upper = 100*(2.235/1.995-1)
    assert pct(rank[5]) > dhr_upper
    paths[2017] = dict.fromkeys([x for x in rank if x!="DHR"][:5],.2)
    variants.append(dict(sample=sample, lost="DHR", archive_pct=pct("DHR"),
                         issuer_rounding_upper_pct=dhr_upper, replacement=rank[5], sixth_pct=pct(rank[5]),
                         new_five=list(paths[2017])))
    for strategy in ("drift", "resize"):
        for level in ("standard","stress"):
            for start, duration in base.INDICES:
                book,_,lots = base.run(spans,strategy,paths,level,start,duration)
                old = float(prior[strategy,level,book["start"],duration][ref])
                target = {12:88000,16:104000}.get(duration)
                if start >= 24 or start + duration <= 12:
                    assert abs(old-book["cash"]) < 1e-5
                rows.append(dict(sample=sample, strategy=strategy,cost=level,start=book["start"],end=book["end"],
                                 months=duration, original=old, sensitivity=book["cash"], delta=book["cash"]-old,
                                 fees=book["fees"], complete_positions=len(lots),drawdown=book["drawdown"],
                                 target=target, original_hit=old>=target if target else "",
                                 sensitivity_hit=book["cash"]>=target if target else ""))
assert len(rows)==1840
def save(name,b):
    dest = OUT/name
    if not dest.exists():
        with dest.open("xb") as handle: handle.write(b)
    assert dest.read_bytes() == b
    return H(dest)
buf = io.StringIO()
w = csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
w.writeheader()
w.writerows(rows)
digest = save("Accounts.csv",buf.getvalue().encode("ascii"))
data = dict(script=H(Path(__file__).resolve()), plan=H(OUT/"Plan.md"), source=H(PRIOR/"Receipt.json"),
            accounts=digest, variants=variants, changed_target_hits=sum(r["original_hit"]!=r["sensitivity_hit"] for r in rows))
save("Receipt.json",(json.dumps(data, indent=2,sort_keys=True)+"\n").encode("ascii"))
print(data)
