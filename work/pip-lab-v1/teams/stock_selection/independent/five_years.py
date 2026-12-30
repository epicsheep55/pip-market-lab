"""Post hoc counterexample to the claim that no lagged rule could select the named stocks."""
import json
import pathlib
import runpy
import statistics
import sys

here = pathlib.Path(__file__).resolve().parent
ledger = runpy.run_path(str(here / "returns.py"))
digest = ledger["digest"]
first = json.loads((here / "Results.json").read_text(encoding="ascii"))
assert __debug__ and sys.version_info[:2] == (3, 12)
assert digest(here / "returns.py") == first["hashes"]["returns.py"]
calendar, yearend = ledger["load"]()
weights, selection = ledger["build_targets"](calendar, yearend)
scores = []
members = []
summary = {}
for cost in ledger["RATES"]:
    for year in range(2016, 2022):
        offset = (year - 2016) * 12
        pair = "+".join(sorted(set(weights["prior"][offset]) - {"SPY"}))
        assert weights[pair][offset] == weights["prior"][offset]
        comparison = {}
        for key in [*ledger["PAIRS"], "prior", "spy", "qqq", "equal"]:
            result = ledger["account"](calendar, weights[key], key, cost, offset, 60, [])
            members.append(result)
            comparison[key] = result[4]
        chosen = comparison[pair]
        others = [comparison[p] for p in ledger["PAIRS"]]
        scores.append([cost, year, year + 4, pair, chosen, 1 + sum(v > chosen for v in others),
                       statistics.mean(others), *[comparison[k] for k in ["prior", "spy", "qqq", "equal"]]])
    sample = [s for s in scores if s[0] == cost]
    summary[cost] = {benchmark: sum(row[4] > row[i] for row in sample)
                     for i, benchmark in enumerate(["lottery", "prior", "spy", "qqq", "equal"], 6)}
assert len(scores) == 12 and len(members) == 384
ledger["save"]("FiveYears.csv", "cost start end selected cash rank lottery prior spy qqq equal", scores)
ledger["save"]("FiveYearPaths.csv", "key cost start months cash drawdown", members)
summary["hashes"] = {n: digest(here / n) for n in [
    "Followup.md", "Results.json", "five_years.py", "FiveYears.csv", "FiveYearPaths.csv"]}
(here / "Followup.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="ascii")
print(json.dumps(summary, indent=2))
