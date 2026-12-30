"""PIP-395. Reconcile the tables independently using the same released rows.

Adapted from the checked round47/expansion/eligibility.py, SHA-256
940bd08e88e812a9666ad5de38de2b55f31db58b64083e2120720828771c74ce.
"""
import csv
from collections import Counter
from decimal import Decimal as D, getcontext
from pathlib import Path


getcontext().prec = 80
folder = Path(__file__).resolve().parent
new, old = folder.parent, folder.parents[2] / "source"
quantum = D("0.000000000001")


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def case(row):
    return row["window"], row.get("feed", row.get("execution")), row["micro"]


def scoped(root, name):
    cols = ("decision", "status") if name == "Reviews.csv" else ("decision", "entry", "exit", "debit", "credit", "net")
    with (root / name).open(encoding="utf-8-sig", newline="") as s:
        for r in csv.DictReader(s):
            if root == old and (r["mode"] != "daily" or r["signal"] != r["execution"]):
                continue
            if not r["symbol"]:
                continue
            yield case(r), {k: r[k] for k in ("symbol", *cols)}


if __name__ == "__main__":
    coins = load(folder / "Coins.csv")
    layers = load(folder / "Layers.csv")
    busy = load(folder / "Busy.csv")
    causes = load(folder / "Causes.csv")
    assert len(coins) == 56 and len(layers) == 24 and len(causes) == 8
    records = {}
    for side, base in (("old", old), ("new", new)):
        data = {case(account): ([], []) for account in causes}
        for i, source in enumerate(("Reviews.csv", "Sales.csv")):
            for key, row in scoped(base, source):
                data[key][i].append(row)
        for account in causes:
            key = case(account)
            relevant, purchased = data.pop(key)
            ledger = [r for r in coins if case(r) == key]
            assert len(ledger) == len({r["symbol"] for r in ledger}) == 7
            assert Counter((r["decision"], r["symbol"]) for r in relevant if r["status"] == "bought") == Counter(
                (s["decision"], s["symbol"]) for s in purchased)
            assert all(D(s["credit"]) - D(s["debit"]) == D(s["net"]) for s in purchased)
            assert len(purchased) == int(account[side + "_bought"])
            blockers = Counter()
            for r in relevant:
                held = [s["symbol"] for s in purchased if s["entry"] <= r["decision"] <= s["exit"]]
                assert len(held) == int(r["status"] == "busy")
                if held:
                    blockers[r["symbol"], held[0]] += 1
            assert blockers == Counter({(r["nominee"], r["held"]): int(r[side])
                                        for r in busy if case(r) == key and int(r[side])})
            reached = [r for r in relevant if r["status"] in ("close", "open", "bought")]
            assert len(reached) == len(relevant) - sum(blockers.values()) - int(account[side + "_late"])
            assert len(reached) == int(account[side + "_failed_size_checks"]) + len(purchased)
            for c in ledger:
                symbol = c["symbol"]
                matches = [r for r in relevant if r["symbol"] == symbol]
                checks = [r for r in reached if r["symbol"] == symbol]
                lots = [r for r in purchased if r["symbol"] == symbol]
                assert len(matches) == int(c[side + "_nominations"])
                assert len(lots) == int(c[side + "_bought"])
                assert sum(D(r["debit"]) for r in lots) == D(c[side + "_debit"])
                reasons = Counter(r["status"] for r in matches)
                assert all(reasons[s] == int(c[side + "_" + s]) for s in ("busy", "late", "close", "open"))
                assert len(checks) == reasons["close"] + reasons["open"] + len(lots)
                assert len(matches) == reasons["busy"] + reasons["late"] + len(checks)
                record = records.setdefault(key + (symbol,), dict(window=key[0], feed=key[1],
                                             micro=key[2], symbol=symbol))
                for field, value in dict(at_close=len(checks), all_at_close=len(reached),
                        refused_close=reasons["close"], at_open=len(checks)-reasons["close"],
                        refused_open=reasons["open"], funded=len(lots)).items():
                    record[side + "_" + field] = value
            for row in (p for p in layers if case(p) == key):
                values = {c["symbol"]: D(c[side + "_" + row["layer"]]) for c in ledger}
                total = sum(values.values())
                high = max(values.values())
                if not total:
                    assert D(row[side + "_total"]) == 0
                    assert all(not row[side + "_" + k] for k in ("top", "top_value", "top_pct", "hhi"))
                    continue
                assert total == D(row[side + "_total"]) and high == D(row[side + "_top_value"])
                assert min(k for k, v in values.items() if v == high) == row[side + "_top"]
                assert (100 * high / total).quantize(quantum) == D(row[side + "_top_pct"])
                assert sum((v / total) ** 2 for v in values.values()).quantize(quantum) == D(row[side + "_hhi"])
    for field in ("nominations", "bought", "debit"):
        subset = [p for p in layers if p["window"] == "full" and p["layer"] == field
                  and p["new_top_value"] and p["old_top_value"]]
        smaller = sum(D(p["new_top_value"])*D(p["old_total"]) < D(p["old_top_value"])*D(p["new_total"])
                      for p in subset)
        print(field, "strictly lower largest share", smaller, "/", len(subset))
    assert len(records) == 56
    with (folder / "Eligibility.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(next(iter(records.values()))), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records.values())
