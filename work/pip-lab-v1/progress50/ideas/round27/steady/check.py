"""Compare archived choices and recorded purchase flags. No prices or scoring."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
base = here.parents[2]
sys.path.insert(0, str(base / "lookup"))
import index


def digest(name):
    return sha256((base / name).read_bytes()).hexdigest()


def data(name):
    return json.loads((base / name).read_bytes())


def rows(name):
    with (base / name).open(encoding="ascii", newline="") as file:
        yield from csv.DictReader(file, strict=True)


db = index.dataset("later", "daily")
catalog = data("lookup/Catalog.json")
assert catalog["checker"] == digest("lookup/index.py")
registered = {r["label"]: r["signature"] for r in catalog["registry"] if r["period"] == "later"}
assert registered == {k: v["fingerprint"] for k, v in db["registry"].items()}
assert len(db["picks"]) == 35 and len(registered) == 56
times = index.c.TIMES["later"]
source = list(rows("source/Picks.csv"))
dates = [row["decision"] for row in source]
assert len(dates) == 1948 and tuple(dates) == times[:1948]
source_proof = data("source/Choices.json")
assert digest("source/Picks.csv") == source_proof["files"]["Picks.csv"]
assert all(row[f] in index.c.ASSETS | {""} for row in source for f in ("kucoin", "binance"))
starts = {"full": 0, "restart": dates.index("2026-08-01T00:00Z")}
goals = {}
report = {"parent_calendar": len(times), "later_dated": 35, "later_digest_only": 21,
          "windows": {}, "daily_records": {}, "files": {}}


def overlap(a, b):
    common, union = len(a & b), len(a | b)
    return {"shared": common, "union": union, "near_95": 20 * common >= 19 * union,
            "exact": a == b}


for window, first in starts.items():
    expected = source_proof["overlap"][window]
    assert len(dates) - first == expected["dates"]
    signals = {f: {(row["decision"], row[f]) for row in source[first:] if row[f]}
               for f in ("kucoin", "binance")}
    goal = signals["kucoin"] & signals["binance"]
    goals[window] = goal
    assert len(goal) == expected["shared"] and len(dict(goal)) == len(goal)
    assert len(signals["kucoin"] | signals["binance"]) == expected["union"]
    chosen = dict(goal)
    signature = sha256(",".join(chosen.get(t, "") for t in dates[first:]).encode("ascii")).hexdigest()
    indexed = {}
    for name, pairs in db["picks"].items():
        subset = {(dates[i], symbol) for i, symbol in pairs if first <= i < len(dates)}
        indexed[name] = overlap(goal, subset)
    assert indexed["plurality"] == overlap(goal, signals["kucoin"])
    report["windows"][window] = {
        "reviews": len(dates) - first, "agreements": len(goal), "ordered_symbols_sha256": signature,
        "source": {name: overlap(goal, picks) for name, picks in signals.items()},
        "catalog_exact": sorted(k for k, item in indexed.items() if item["exact"]),
        "catalog_near": sorted(k for k, item in indexed.items() if item["near_95"]),
        "best_other": max((x["shared"] / x["union"], k) for k, x in indexed.items()
                          if k != "plurality")
    }


for folder, receipt, expected in (("source", "Receipt.json", 16),
                                  ("ideas/round25", "Release.json", 8),
                                  ("feasible", "Receipt.json", 4)):
    files = data(f"{folder}/{receipt}")["files"]
    for name in ("Accounts.csv", "Reviews.csv"):
        path = f"{folder}/{name}"
        assert digest(path) == files[name]
        report["files"][path] = files[name]

    def key(row):
        if row.get("mode", "daily") != "daily" or row.get("period") == "early":
            return None
        window = row.get("window") or {"later": "full", "recent": "restart"}[row["period"]]
        return window, row.get("signal", row.get("feed", "size_vote")), row.get("execution", "matched"), row["micro"]

    settled = {}
    for row in rows(f"{folder}/Accounts.csv"):
        account = key(row)
        if account:
            assert account not in settled and row["missing"] == row["unresolved"] == "0"
            settled[account] = int(row["sales"])
    assert len(settled) == expected
    reviews, purchased, outside = Counter(), Counter(), Counter()
    nominations = defaultdict(set)
    for row in rows(f"{folder}/Reviews.csv"):
        account = key(row)
        if not account:
            continue
        assert account in settled
        window, signal, _, _ = account
        i = starts[window] + reviews[account]
        assert row["decision"] == times[i]
        reviews[account] += 1
        if row["status"] == "bought":
            purchased[account] += 1
        if i >= len(dates):
            assert folder == "feasible"
            continue
        if folder != "feasible":
            assert row["symbol"] == source[i][signal]
        if row["symbol"]:
            event = (row["decision"], row["symbol"])
            nominations[account].add(event)
            if row["status"] == "bought" and event not in goals[window]:
                outside[account] += 1
    assert purchased == Counter(settled)
    checked = {}
    for account in sorted(settled):
        window = account[0]
        finish = len(times) if folder == "feasible" else len(dates)
        assert reviews[account] == finish - starts[window]
        match = overlap(goals[window], nominations[account])
        assert not match["exact"] and outside[account] > 0
        checked["|".join(account)] = {**match, "purchases_outside_agreement": outside[account]}
    report["daily_records"][folder] = checked

for path in ("lookup/Catalog.json", "source/Picks.csv", "source/Choices.json", "source/Receipt.json",
             "ideas/round25/Release.json", "feasible/Receipt.json"):
    report["files"][path] = digest(path)
payload = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
out = here / "Check.json"
if sys.argv[1:] == ["save"]:
    with out.open("xb") as file:
        file.write(payload)
else:
    assert not sys.argv[1:]
assert out.read_bytes() == payload
print(report["windows"])
print({k: len(v) for k, v in report["daily_records"].items()})
