"""Additional challenge of the publicized study variants after the primary rebuild."""
import itertools
import json
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild import HOME, SMALL, check, encode, load, plans, run, save, sha
from match import BASE, REBUILT, compare, rows, verify


class Calendar:
    """Provide one weight vector per month to the same dollar ledger."""
    def __init__(self, months, targets):
        self.remaining = iter(zip(months, targets, strict=True))

    def __getitem__(self, year):
        date, weight = next(self.remaining)
        check(year == int(date[:4]), "shifted year")
        return weight


def main():
    check(sha(HOME/"Rebuilt.json") == REBUILT and sha(HOME/"rebuild.py") ==
          json.loads((HOME/"Rebuilt.json").read_bytes())["code"], "changed rebuild")
    prices, universe, _ = load()
    _, book = plans(prices, universe)
    ds = [d for d in prices if d < "2026-07"]
    by_month = {m:list(g) for m,g in itertools.groupby(ds, key=lambda d:d[:7])}
    month_ids = list(by_month)
    opens = {m:g[0] for m,g in by_month.items()}
    ends = {m:g[-1] for m,g in by_month.items()}
    clock = month_ids[13:]
    check(len(clock) == 126 and clock[0] == "2016-01", "start date")
    years = range(2016,2027)

    def lookup(effective):
        k = month_ids.index(effective)
        base, final = ends[month_ids[k-13]], ends[month_ids[k-1]]
        history = [d for d in ds if base <= d <= final]
        eligible = {ticker for ticker in universe if all(ticker in prices[d] for d in history)}
        ranking = sorted(eligible, key=lambda s: (prices[base][s]/prices[final][s],s))
        row = dict(first=base, signal=final, effective=opens[effective], sessions=len(history), eligible=len(eligible),
                   excluded="+".join(sorted(universe-eligible)), top=ranking[0], second=ranking[1])
        return row, ranking
    inspect = {m:lookup(m) for m in clock}

    def alloc(pair):
        a, b = pair[:2]
        check(a != b, "duplicate holding")
        return {"SPY": 0.8, a: 0.1, b: 0.1}

    def account(name, weights, skip=0):
        use = clock[skip:]
        check(len(weights) == len(use), "weight count")
        return run([by_month[m] for m in use], prices, name, Calendar(use, weights), "standard", "retain")[0]

    diagnostics, staggered, signals = {}, {}, {}
    jan = {y: inspect[str(y)+"-01"][1] for y in years}
    chosen = {s for ordered in jan.values() for s in ordered[:2]}
    check(len(chosen) > 2, "selection coverage")
    for year in years:
        check(alloc(jan[year]) == book["wide"][year], "calendar change")
    for sym in sorted(chosen):
        for replace in [False, True]:
            weights = []
            for m in clock:
                rank = jan[int(m[:4])]
                target = alloc([s for s in rank if s != sym]) if not replace else alloc(rank)
                if replace and sym in target:
                    target["SPY"] += target.pop(sym)
                weights.append(target)
            key = ("replace_" if replace else "rerank_") + sym
            diagnostics[key] = account(key, weights)
    for y in years:
        key = "year_"+str(y)
        weights = [{"SPY": 1.} if m.startswith(str(y)) else book["wide"][int(m[:4])] for m in clock]
        diagnostics[key] = account(key, weights)
    for k in range(1,13):
        key = "anniversary_%02d" % k
        weights = []
        for m in clock:
            if int(m[5:]) == k:
                record, ranked = inspect[m]
                signals[key,opens[m]] = dict(strategy=key, **record)
                target = alloc(ranked)
            if m >= "2017-01":
                weights.append(target)
        staggered[key] = account(key, weights, 12)
    for key in ["spy", "qqq", "eight", "named", "first_pair"]:
        staggered[key] = account(key, [book[key][int(m[:4])] for m in clock[12:]], 12)

    # Generate independently from the prior-only eligible list. No filtering of any draw by outcomes.
    baskets = {y:sorted(jan[y]) for y in years}
    generator, simulated = random.Random(257), []
    for i in range(1,2049):
        lottery = {y: generator.sample(baskets[y], k=2) for y in years}
        target = {y: alloc(lottery[y]) for y in years}
        result = run([by_month[m] for m in clock], prices, "lottery", target, "standard", "retain")[0]
        simulated.append(dict(draw=i, **{"y"+str(y): "+".join(lottery[y]) for y in years}, cash=result["cash"],
                              fees=result["fees"], drawdown=result["drawdown"], full_closures=result["closures"]))

    receipt = verify(BASE, False)
    diffs, counts = Counter(), {}
    for file, original in [("Diagnostics", diagnostics), ("Calendar", staggered), ("ShiftDates", signals)]:
        checked = set()
        for published in rows(BASE/(file+".csv")):
            key = (published["strategy"], published["effective"]) if file == "ShiftDates" else published["strategy"]
            check(key not in checked, "duplicate row")
            compare(original[key], published, key, diffs)
            checked.add(key)
        check(checked == set(original), "incomplete review")
        counts[file] = len(checked)
    for own, published in zip(simulated, rows(BASE/"Draws.csv"), strict=True):
        index = own["draw"]
        for field in ["draw","full_closures"]+["y"+str(y) for y in years]:
            check(str(own.pop(field)) == published.pop(field), f"draw {index} {field}")
        compare(own, published, index, diffs)
    counts["Draws"] = len(simulated)
    cash = [r["cash"] for r in simulated]
    wide = next(float(r["cash"]) for r in rows(HOME/"Accounts.csv") if r["strategy"] == "wide" and
                r["cost"] == "standard" and r["mode"] == "retain" and r["months"] == "126")
    lottery = dict(lower_than_wide=sum(v < wide for v in cash), mean=statistics.mean(cash),
                   median=statistics.median(cash), minimum=min(cash), maximum=max(cash))
    series = {k:row["cash"] for k,row in staggered.items()}
    omission = {k:row["cash"] for k,row in diagnostics.items()}
    proof = dict(observed=receipt, counts=counts, maximum_differences=diffs, mismatches=0, lottery=lottery,
                 code={k:sha(HOME/k) for k in ["extend.py","match.py","rebuild.py"]},
                 cash_by_calendar=series, cash_by_omission=omission, paired_selections=11*len(simulated))
    print("verified", save("Extension.json", encode(proof)), counts, lottery)


if __name__ == "__main__":
    main()
