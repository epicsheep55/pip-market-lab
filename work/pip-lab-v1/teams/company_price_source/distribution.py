"""PIP-297, supplementary GE/GEV sensitivity. PIP-287 engine, unchanged."""
from pathlib import Path
import importlib.util
import json

HOME = Path(__file__).resolve().parent

def module(path):
    spec = importlib.util.spec_from_file_location("loaded", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

a = module(HOME / "audit.py")
a.fixed(HOME / "Distribution.md", "755985a5b01adaaa6d175db93529ff002c832f4d317579892f45dd3887c604e4")
a.fixed(HOME / "distribution.py")
a.pinned()
p = module(a.STUDY / "study.py")
inputs = a.rows(HOME / "DistributionMarks.csv")
a.ensure([r["ticker"] for r in inputs] == ["GE","GE","GEV"], "symbols")
a.ensure([r["period_end"] for r in inputs] == ["2023-12-31","2024-12-31","2024-12-31"], "periods")
def mark(row, offset=0.):
    return (int(row["value_usd"])+offset) / int(row["shares"])
def group_return(offset):
    numerator = 4*mark(inputs[1], offset) + mark(inputs[2], offset)
    denominator = 4*mark(inputs[0], -offset)
    return 100*(numerator/denominator-1.)
before, after = group_return(-.5), group_return(.5)
signals = [x for x in a.rows(HOME / "Slots.csv") if x["selection"] == "2025"]
a.ensure(signals[-1]["ticker"] == "META" and before > float(signals[-1]["prior_pct"]), "no displacement")
a.ensure(before > float(signals[2]["prior_pct"]) and after < float(signals[1]["prior_pct"]), "rank")
names, spans, archive = p.history()
schedules, _, _ = p.make_schedules(names, spans)
old = schedules["drift"]
new = {y: t.copy() for y,t in old.items()}
new[2025] = dict.fromkeys(("NVDA","AVGO","GE","NFLX","WMT"), .2)
a.ensure(set(old[2025]) - set(new[2025]) == {"META"} and set(new[2025]) - set(old[2025]) == {"GE"}, "change")
records, highlights, counts = [], [], {}
reviews = [r for r in a.rows(a.INPUT / "Accounts.csv") if r["strategy"] == "drift"]
index = {block[0][0][:7]: n for n,block in enumerate(spans[13:])}
def evaluate(r, path):
    return p.run(spans, "drift", path, r["cost"], index[r["start"]], int(r["months"]))[0]
originals = [evaluate(r, old) for r in reviews]
errs = [abs(model["cash"]-float(r["cash"])) for model,r in zip(originals,reviews,strict=True)]
a.ensure(len(errs) == 460 and max(errs) < .00001, "original")
for model,r in zip(originals,reviews,strict=True):
    other = evaluate(r, new)
    out = {k:r[k] for k in ("cost","start","end","months")}
    out.update(original=model["cash"], alternative=other["cash"], delta=other["cash"]-model["cash"],
               fees=other["fees"], full_closures=other["closures"], drawdown=other["drawdown"])
    records.append(out)
    if (r["start"],int(r["months"])) in (("2016-01",126),("2025-01",12),("2025-03",16)):
        highlights.append(out)
for cost in p.COSTS:
    for n, threshold in ((12,88000),(16,104000)):
        sub = [x for x in records if x["cost"] == cost and int(x["months"]) == n]
        a.ensure(len(sub) == 127-n, "window count")
        counts[f"{cost}_{n}"] = dict(windows=len(sub),
                   original_hits=[x["start"] for x in sub if x["original"] >= threshold],
                   alternative_hits=[x["start"] for x in sub if x["alternative"] >= threshold],
                   changed=sum(abs(x["delta"]) >= .00001 for x in sub))
receipt = dict(inputs=a.FILES, price_only_pct=group_return(0), low_pct=before, high_pct=after,
               original_fifth_pct=float(signals[-1]["prior_pct"]), highlights=highlights,
               original_accounts=len(errs), max_difference=max(errs), counts=counts,
               changed_year=2025, changed_membership=list(new[2025]),
               terms="https://www.geaerospace.com/sites/default/files/ge_8k_04112024.pdf#page=2",
               sha256=a.record("DistributionCases.csv", records))
print(a.record("Distribution.json", receipt),group_return(0),highlights,counts)
