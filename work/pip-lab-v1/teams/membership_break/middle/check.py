"""Re-rank disclosed annual totals with the five local leaders. No price or execution model."""
import ast
import csv
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COVERAGE = ROOT.parent / "historical_membership" / "coverage.py"
COUNTER = HERE / "Counterexamples.csv"
LEADERS = ROOT / "Leaders.csv"
SIGNALS = ROOT / "Signals.csv"
assert sys.version_info[:2] == (3, 12)
digest = lambda path: sha256(path.read_bytes()).hexdigest()
receipt = json.loads((ROOT / "Receipt.json").read_text(encoding="utf-8"))
for path in (LEADERS, SIGNALS):
    assert digest(path) == receipt["outputs"][path.name]
assert digest(COVERAGE) == receipt["files"]["teams/historical_membership/coverage.py"]
stocks = next(node.value.func.value.value for node in ast.parse(COVERAGE.read_bytes()).body
              if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "COMPANIES")
universe = set(stocks.split())
assert len(universe) == 128


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def rank(values):
    return sorted(values, key=lambda sym: (-values[sym], sym))[:5]


def percentage(last, first):
    return (last / first - 1) * 100


data = rows(COUNTER)
assert len(data) == len({(r["signal_year"], r["ticker"]) for r in data}) == 10
results = {}
for signal in rows(SIGNALS):
    year = signal["signal"][:4]
    if year not in {"2020", "2021", "2022", "2023"}:
        continue
    original = {r["ticker"]: D(r["adjusted_pct"]) for r in rows(LEADERS)
                if r["signal"] == signal["signal"] and r["original_rank"]}
    assert rank(original) == signal["original"].split("+") and len(original) == 5
    fifth = min(original.values())
    assert fifth == D(signal["fifth_pct"])
    extras = {}
    for r in data:
        if r["signal_year"] != year:
            continue
        ticker = r["ticker"]
        assert ticker not in universe and ticker not in extras
        assert r["roster_first_observed"] <= signal["signal"] < (r["roster_first_out"] or "9999-12-31")
        assert r["document_date"] > signal["entry"]
        base, end, h0, h1 = (D(r[k]) for k in ("tsr_base", "tsr_end", "base_half_unit", "end_half_unit"))
        extras[ticker] = (percentage(end - h1, base + h0), percentage(end, base),
                          percentage(end + h1, base - h0))
        assert extras[ticker][0] > fifth
    merged = rank(original | {k: v[1] for k, v in extras.items()})
    variants = [rank(original | dict(zip(extras, selected, strict=True)))
                for selected in product(*[(bounds[0], bounds[2]) for bounds in extras.values()])]
    assert all(set(names) == set(merged) for names in variants)
    missed = [symbol for symbol in rank(original) if symbol not in merged]
    results[year] = {
        "entry": signal["entry"], "fifth_pct": float(fifth),
        "reported_pct_low_center_high": {k: [round(float(a), 6) for a in v] for k,v in extras.items()},
        "partial_augmented": merged, "conditional_displaced": missed, "rounding_combinations": len(variants)
    }
assert set(results) == {r["signal_year"] for r in data}
report = {
    "scope": "Conditional annual rank test. Zero new complete daily histories and zero trades.",
    "input_sha256": {x.name: digest(x) for x in (COVERAGE, LEADERS, SIGNALS, COUNTER, Path(__file__))},
    "python": sys.version.split()[0],
    "signals": results,
    "conditional_changes": sum(len(r["conditional_displaced"]) for r in results.values())
}
(HERE / "RankCheck.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
print(report["conditional_changes"], "conditional changes")
