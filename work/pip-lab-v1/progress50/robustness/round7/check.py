"""Only the two later schedules and the previously supplied bounds."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import csv
import json
import sys

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
root = Path(__file__).resolve().parents[2] / "support"


def checked(name, pin):
    path = root / name
    assert sha256(path.read_bytes()).hexdigest() == pin, name
    return path


def select(name):
    with checked(name, receipt["files"][name]).open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            if row["period"] == "later" and row["strategy"] in ("confirmed", "plurality"):
                yield (row["strategy"], row["micro"]), row


extension = json.loads(checked("Extension.json", "4bbbd14559abdaa3f0593d9dd361572ad51abaa068b1a43e2c4ab92c5fcb822d").read_bytes())
assert extension["bounds"] == "0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db"
tests = json.loads(checked("../mix/Result.json", extension["bounds"]).read_bytes())["tests"]
agreement = json.loads(checked("Agreement.json", extension["support"]).read_bytes())
assert agreement["aligned"]
receipt = json.loads(checked("Receipt.json", agreement["ledger"]).read_bytes())
keys = {(s, m) for s in ("confirmed", "plurality") for m in ("0", "200", "310", "3100")}
checks = {(r["method"], r["micro"]): r for r in extension["checks"]}
records = list(select("Accounts.csv"))
accounts = dict(records)
assert set(accounts) == set(checks) == keys and len(records) == len(extension["checks"]) == 8
flows = {k: Counter() for k in keys}
counts = Counter()
for key, row in select("Sales.csv"):
    flows[key][row["symbol"]] += F(row["net"])
    counts[key] += 1
for key, row in accounts.items():
    ledger, test, report = flows[key], tests[key[1]], checks[key]
    total = F(row["total_net"])
    assert total == sum(ledger.values()) == F(row["cash"]) - 8
    assert counts[key] == int(row["sales"]) and int(row["missing"]) == int(row["unresolved"]) == 0
    values = []
    for field, weight, limit, cap, flag in (
        ("first", F(19, 20), "simple", "old_limit", "old_simple_holds"),
        ("second", F(test["weight_zec"]), "upper", "old_upper", "old_tight_holds"),
    ):
        score = total - weight * ledger["ZEC"] - (1 - weight) * ledger["SOL"]
        bound = F(test[limit])
        assert 0 <= weight <= 1 and score == F(report[field]) and bound == F(report[cap])
        assert score < bound and report[flag] is True
        values.extend((score, bound - score))
    print(*key, "score, margin for each test", *(f"{v:.15f}" for v in values))
assert extension["all_earlier_upper_bounds_apply"] is True
