"""Reconcile independent outputs with both published portfolios. Never import either scoring engine."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild import HOME, LAB, PREVIOUS, INPUT, check, encode, sha, save

BASE = HOME.parent / "results"
PRIOR = {"prior": "eight", "GOOGL+NVDA": "named", "spy": "spy", "qqq": "qqq", "cash": "cash",
         "prior_no_nvda": "prior_no_nvda"}
NEW = {"eight", "wide", "wide_no_nvda", "spy", "qqq", "cash", "named", "first_pair"}
REBUILT = "986410a2954ade0b96d397a13b4a04e943a7271cc68bc0f7a1930ae40bc3d049"
TEXT = set("strategy cost mode start end month first signal effective top second excluded".split())
INTEGER = set("buys sales closures months goal_months loss_months full_payouts eligible sessions".split())


def rows(file):
    with file.open(encoding="ascii", newline="") as data:
        return list(csv.DictReader(data))


def verify(source, old):
    receipt = source / "Evidence.json"
    if old:
        check(sha(receipt) == INPUT["teams/stock_selection/results/Evidence.json"], "previous seal")
    evidence = json.loads(receipt.read_bytes())
    seal = source.parent/"Seal.json"
    check(sha(seal) == evidence["seal"], "seal mismatch")
    if not old:
        for key, wanted in json.loads(seal.read_bytes())["files"].items():
            check(sha(LAB/key) == wanted, "code or input drift " + key)
    for k, digest in evidence["files" if old else "csv_sha256"].items():
        check(sha(source / (k + ".csv")) == digest, "published results drift")
    return sha(receipt)


def compare(a, b, key, errors):
    check(set(a) == set(b), "schema " + str(key))
    for f in a:
        if f in TEXT:
            ok = a[f] == b[f]
        elif f in INTEGER:
            ok = int(a[f]) == int(b[f])
        else:
            gap = abs(float(a[f]) - float(b[f]))
            ok = gap < (1e-8 if f == "drawdown" else 1e-5)
            if f == "paid":
                ok = ok and round(float(a[f])*100) == round(float(b[f])*100)
            errors[f] = max(errors[f],gap)
        check(ok, f"{key} {f}: {a[f]} != {b[f]}")


def reconcile(source, old):
    receipt = verify(source, old)
    counts = {}
    diffs = Counter()
    for tab in ["Accounts", "Months", "Signals"]:
        observed = {}
        fields = ["strategy", "cost", "mode"] + (["start", "end"] if tab == "Accounts" else ["month"])
        if tab == "Signals":
            fields = ["strategy", "effective"]
        for row in rows(source/(tab+".csv")):
            if old:
                if tab == "Signals":
                    row["strategy"] = row.pop("key")
                    if row["strategy"] not in PRIOR:
                        continue
                    check(row.pop("first_used") == row["effective"], "previous signal delay")
                    check(row.pop("direct") == row["top"]+"+"+row["second"] or row["strategy"] not in PRIOR,
                          "previous selection")
                    row.pop("spy")
                if row["strategy"] not in PRIOR:
                    continue
                row["strategy"] = PRIOR[row["strategy"]]
            key = tuple(row[f] for f in fields)
            check(key not in observed, "duplicate result " + str(key))
            observed[key] = row
        count = 0
        local = "Selections" if tab == "Signals" else tab
        for row in rows(HOME/(local+".csv")):
            if old:
                if row["strategy"] not in PRIOR.values() or (tab == "Accounts" and row["mode"] == "pay" and row["months"] == "12"):
                    continue
            elif row["strategy"] not in NEW:
                continue
            if tab == "Signals":
                row["first"], row["signal"] = row.pop("base"), row.pop("through")
                row["eligible"], row["excluded"] = row.pop("available"), row.pop("missing").replace(" ", "+")
                if old:
                    for f in ("eligible", "excluded", "sessions"):
                        row.pop(f)
            key = tuple(row[f] for f in fields)
            compare(row, observed.pop(key), key, diffs)
            count += 1
        check(not observed, "missing independent rows")
        counts[tab] = count
    expected = [2142, 4536, 22] if old else [5616, 6048, 33]
    check(list(counts.values()) == expected, "scope")
    return dict(receipt=receipt, counts=counts, max_absolute_difference=diffs, mismatches=0)


def main():
    check(sha(HOME/"Rebuilt.json") == REBUILT, "independent receipt")
    receipt = json.loads((HOME/"Rebuilt.json").read_bytes())
    check(sha(HOME/"rebuild.py") == receipt["code"], "independent code")
    for tab, digest in receipt["outputs"].items():
        check(sha(HOME/(tab+".csv")) == digest, "independent output drift")
    prior = reconcile(PREVIOUS, True)
    print("Prior", prior)
    if sys.argv[1:] == ["all"]:
        result = dict(pip246=prior, pip257=reconcile(BASE,False), code=sha(Path(__file__)), rebuilt=REBUILT)
        print(result["pip257"])
        print(save("Match.json",encode(result)))


if __name__ == "__main__":
    main()
