"""Challenge the 31-label upper bounds with only the two added later schedules."""
import csv
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODES = ("daily", "continuation")
FEES = ("0", "200")
BASE = F(8)


def verified(name, pin):
    path = ROOT / name
    assert sha256(path.read_bytes()).hexdigest() == pin, name
    return path


def by_settlement():
    verified("robustness/round17/Bounds.md", "845b5c44abd314df8d1bf7b10ac1d64e09ddadc91495d972b85131a9d0645d02")
    previous = json.loads(verified("mix/Result.json",
        "0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db").read_bytes())["tests"]
    receipt = json.loads(verified("feasible/Receipt.json",
        "deec620551be221ad6e80aec6213241fd05925615f964c4f271d9a07a74f957c").read_bytes())
    keys = {(method, fee) for method in MODES for fee in FEES}

    def ledger(name):
        with verified("feasible/" + name, receipt["files"][name]).open(encoding="ascii", newline="") as stream:
            for line in csv.DictReader(stream):
                key = (line["mode"], line["micro"])
                if line["period"] == "later" and key in keys:
                    yield key, line

    accounts = list(ledger("Accounts.csv"))
    assert len(accounts) == 4 and set(dict(accounts)) == keys
    series = {k: [] for k in keys}
    for k, row in ledger("Sales.csv"):
        series[k].append((row["exit"], row["symbol"], F(row["settled"])))

    results = {}
    for key, account in accounts:
        assert int(account["unresolved"]) == int(account["missing"]) == 0
        assert len(series[key]) == int(account["sales"])
        previous_exit, balance = "", BASE
        without_zec, without_sol = F(0), F(0)
        for stamp, name, settled in series[key]:
            assert name and previous_exit < stamp
            gain = settled - balance
            if name != "ZEC":
                without_zec += gain
            if name != "SOL":
                without_sol += gain
            previous_exit, balance = stamp, settled
        assert balance == F(account["cash"])
        assert account["top"] == "ZEC" and BASE + without_zec == F(account["no_asset"])
        test = previous[key[1]]
        scores = []
        print(*key, len(series[key]), "settlements, excluding ZEC / SOL",
              f"{without_zec:.12f}", f"{without_sol:.12f}")
        for weight, field in ((F(19, 20), "simple"), (F(test["weight_zec"]), "upper")):
            assert 0 <= weight <= 1
            value = weight * without_zec + (1 - weight) * without_sol
            margin = F(test[field]) - value
            print(field, value, f"{value:.15f}", "room below bound", f"{margin:.15f}")
            assert margin > 0, (key, field, margin)
            scores.append(value)
        results[key] = (without_zec, without_sol, *scores)
    return results


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
    observed = by_settlement()
    sys.path.insert(0, str(HERE))
    from independent import independent
    assert independent() == observed
    print("All four deletion pairs and eight scores matched exactly.")
