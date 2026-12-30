"""Trace two recorded weekly ledgers, without making new selections."""
from collections import Counter
import csv
from decimal import Decimal as D
from hashlib import file_digest
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[2] / "Sales.csv"
FIXED = D("0.0031")
CAP = D("0.62")


def load():
    with SOURCE.open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == (
            "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925")
    data = {"0": {}, "3100": {}}
    balances = dict.fromkeys(data, D(8))
    exits = dict.fromkeys(data, "")
    with SOURCE.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            m = row["micro"]
            if row["rule"] != "robustness/omit_jump" or row["span"] != "all" or m not in data:
                continue
            fee = D(m) / 1_000_000
            key = (row["symbol"], row["entry"])
            assert key not in data[m] and exits[m] < row["decision"] < row["entry"] <= row["exit"]
            exits[m] = row["exit"]
            for field in "debit credit net gross buy sell units settled".split():
                row[field] = D(row[field])
            assert row["units"] * row["buy"] * D("1.001") + fee == row["debit"]
            assert row["units"] * row["sell"] * D("0.999") - fee == row["credit"]
            assert row["debit"] <= min(CAP, balances[m] / 10) == CAP
            assert row["credit"] - row["debit"] == row["net"]
            balances[m] += row["net"]
            assert balances[m] == row["settled"]
            data[m][key] = row
    return data["0"], data["3100"]


def trace(base, high):
    dropped, = base.keys() - high.keys()
    assert list(high) == [k for k in base if k != dropped]
    print("Missing", dropped, "base units", base[dropped]["units"],
          "debit", base[dropped]["debit"], "plus charge", base[dropped]["debit"] + FIXED)
    resized = Counter()
    size_delta = D(0)
    for key, b in base.items():
        over = b["debit"] + FIXED > CAP
        if key == dropped:
            assert over
            continue
        h = high[key]
        assert all(h[col] == b[col] for col in ("decision", "exit", "reason", "buy", "sell"))
        assert h["units"] <= b["units"] and (h["units"] < b["units"]) == over
        if over:
            resized[key[0]] += 1
        delta = (h["units"] - b["units"]) * (b["sell"] * D(".999") - b["buy"] * D("1.001"))
        assert delta == h["net"] - b["net"] + FIXED * 2
        size_delta += delta
    print("Common", len(high), "unchanged sizes", len(high) - resized.total(),
          "reduced", resized.total(), dict(resized))
    winner = max(base, key=lambda k: base[k]["net"])
    for book in (base, high):
        assert all(r["net"] < book[winner]["net"] for k, r in book.items() if k != winner)
    assert base[winner]["units"] == high[winner]["units"]
    print("Same winner", winner, "base", base[winner]["net"], "high", high[winner]["net"])
    print("Drop effect", -base[dropped]["net"], "resize effect", size_delta)
    for omit in (None, winner):
        a, b = [D(8) + sum(r["net"] for k, r in ledger.items() if k != omit) for ledger in (base, high)]
        sides = 2 * (len(high) - int(omit is not None))
        paid = sides * FIXED
        assert b == a - base[dropped]["net"] + size_delta - paid
        print("Omit", omit, "base", a, "before fixed charges at recorded high sizes", b + paid,
              "sides", sides, "fixed", paid, "high", b)
        if omit:
            assert b < 8 < b + paid
            print("Base trades held fixed after omission, fee-only arithmetic", a - 2 * FIXED * (len(base) - 1))


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    trace(*load())
