"""Read-only verification of seals, dates, passive paths and the five-year extension."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

base = Path(__file__).resolve().parent
src = base.parents[2] / "multi_asset"


def rows(name):
    with name.open(encoding="ascii") as f:
        return list(csv.DictReader(f))


def hash_of(name):
    return hashlib.sha256(name.read_bytes()).hexdigest()


assert __debug__
for receipt in ["Results.json", "Followup.json"]:
    for filename, sha in json.loads((base / receipt).read_text())["hashes"].items():
        loc = src if filename in {"Adjusted.csv", "Portfolio.md"} else base
        assert sha == hash_of(loc / filename)
for seal in ["Lock.json", "LockFollowup.json"]:
    for row in json.loads((base / seal).read_text()):
        assert hash_of(base / Path(row["Path"]).name) == row["Hash"].lower()

prices = rows(src / "Adjusted.csv")
dates = [r["Date"] for r in prices]
months = sorted({day[:7] for day in dates if "2016-01" <= day[:7] <= "2026-06"})
paths = rows(base / "Paths.csv")
follow = rows(base / "FiveYearPaths.csv")
errors = []
risks = []
for result in paths + follow:
    ticker = result["key"].upper()
    if ticker not in ("SPY", "QQQ"):
        continue
    fee = {"standard": .0005, "stress": .002}[result["cost"]]
    start = months.index(result["start"])
    finish = months[start + int(result["months"]) - 1]
    marks = [float(row[ticker]) for row in prices if result["start"] <= row["Date"][:7] <= finish]
    high = 40000
    risk = 0.
    for quote in marks:
        cash = 39999 / (1 + fee) * (quote / marks[0]) * (1 - fee) - 1
        high = max(high, cash)
        risk = max(risk, 1 - cash / high)
    errors.append(abs(cash - float(result["cash"])))
    risks.append(abs(risk - float(result["drawdown"])))
assert len(errors) == 496 and max(errors) < 1e-5 and max(risks) < 1e-8

for row in rows(base / "FiveYears.csv"):
    year = int(row["start"])
    prior = [r for r in prices if r["Date"] < str(year)]
    earlier = [r for r in prior if r["Date"] < str(year - 1)]
    universe = "COST GOOGL JNJ JPM KO NVDA WMT XOM".split()
    top = sorted(universe, key=lambda t: -float(prior[-1][t]) / float(earlier[-1][t]))[:2]
    assert "+".join(sorted(top)) == row["selected"]
    run = {r["key"]: float(r["cash"]) for r in follow if r["cost"] == row["cost"] and r["start"] == str(year) + "-01"}
    for key in ("spy", "qqq", "equal", "prior"):
        assert run[key] == float(row[key])
    pairs = [x for k, x in run.items() if "+" in k]
    assert len(pairs) == 28 and run[row["selected"]] == float(row["cash"])
    assert 1 + sum(x > float(row["cash"]) for x in pairs) == int(row["rank"])
    assert abs(mean(pairs) - float(row["lottery"])) < 1e-6

print(json.dumps(dict(passive_paths=len(errors), max_dollar_error=max(errors),
                      max_drawdown_error=max(risks), verified_five_year_rows=12), indent=2))
