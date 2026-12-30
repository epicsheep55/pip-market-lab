"""PIP-293 compare the separately computed output files only after sealing them."""
import json
import sys
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import ROOT, rows, sha, write

THEIRS = ROOT.parent / "results"
KEYS = ["strategy", "cost", "policy", "scenario", "start"]
MONEY = "closing fees realized open_gain exit_fee free protected".split()
COUNTS = "buys sales closures active".split()
FIELDS = {
    "Months": MONEY + COUNTS + "drawdown opening gain request paid".split(),
    "Cohorts": MONEY + COUNTS + "drawdown months paid full partial zero trigger trigger_value active_gain gain12_active paid12_active month12 month16".split(),
}
OTHER = dict(zero="missed", gain12_active="initial_gain", month12="first12", month16="first16")


def compare(tab):
    cols = KEYS + (["month"] if tab == "Months" else [])
    def index(path):
        records = rows(path)
        idx = {tuple(row[k] for k in cols): row for row in records}
        assert len(idx) == len(records)
        return idx
    own = ROOT/(tab+".csv")
    lead = THEIRS/(tab+".csv")
    computed, reference = index(own), index(lead)
    assert set(computed) == set(reference), (len(computed),len(reference),list(set(computed)-set(reference))[:2])
    errors, examples, maxima = Counter(), [], {}
    for key, mine in computed.items():
        theirs = reference[key]
        for field in FIELDS[tab]:
            x, y = mine[OTHER.get(field, field)], theirs[field]
            if field == "trigger" or x == "" or y == "":
                ok = x == y
            else:
                difference = abs(D(x) - D(y))
                maxima[field] = max(maxima.get(field, D(0)), difference)
                if field in COUNTS + "months full partial zero paid request paid12_active".split():
                    ok = difference == 0
                else:
                    ok = difference < D("1e-8" if field == "drawdown" else "1e-5")
            if not ok:
                errors[field] += 1
                if len(examples) < 8:
                    examples.append((key, field, x, y))
    return dict(rows=len(computed), fields=FIELDS[tab], comparisons=len(computed)*len(FIELDS[tab]),
        max_errors={f:str(v) for f,v in maxima.items()}, examples=examples, disagreements=errors,
        rebuilt=sha(own), lead=sha(lead))


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    primary = json.loads((ROOT/"Primary.json").read_bytes())
    assert primary["outputs"]["Months"] == sha(ROOT/"Months.csv")
    parts = ["Months"]
    if len(sys.argv)>1 and sys.argv[1]=="all":
        second = json.loads((ROOT/"Cohorts.json").read_bytes())
        assert second["primary"] == sha(ROOT/"Primary.json")
        assert second["output"] == sha(ROOT/"Cohorts.csv")
        parts.append("Cohorts")
    receipt = {k:compare(k) for k in parts}
    print(json.dumps(receipt, indent=2))
    assert not any(r["disagreements"] for r in receipt.values())
    if "Cohorts" in parts:
        print(write("Match.json", dict(rebuild=sha(ROOT/"Cohorts.json"),
            verifier=sha(ROOT/"compare.py"), tables=receipt)))
