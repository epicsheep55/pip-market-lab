"""Separate arithmetic check of saved starts and later paired windows, without importing windows.py."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
import csv
import json

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "pulse33"
SCALE = 10**12
CAP = 40000*SCALE


def exact(dollars):
    scaled = D(dollars)*SCALE
    assert scaled == int(scaled)
    return int(scaled)


def fmt(units):
    return format(D(units)/SCALE, ".2f")


def table(path):
    with path.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def key(row):
    return row["market"], row["span"], row["rule"], row["fee"]


def check():
    # Build independent integer ledgers. Use saved changes for crypto and levels for stock.
    paths = defaultdict(dict)
    for a in json.loads((SOURCE/"ideas/critic/Check.json").read_bytes())["cases"]:
        if a["capital"] == 40000:
            level = CAP
            for m in a["monthly"]:
                new = exact(m["closing"])
                paths["stock", a["period"], a["rule"], a["cost"]][m["month"]] = new-level
                level = new
    exposure = {}
    for r in table(SOURCE/"robustness/Months.csv"):
        if exact(r["budget_usd"]) == CAP:
            k = ("crypto", r["span"], r["strategy"], r["cost"])
            paths[k][r["month"]] = exact(r["change_usd"])
            exposure[k, r["month"]] = (r["cash_usd"], int(r["open_positions"]))
    starts, later = table(HERE/"Starts.csv"), table(HERE/"Continuing.csv")
    assert set(paths) == set(map(key, starts)) and len(starts) == 34
    pairs = table(HERE/"CostPairs.csv")
    for r in pairs:
        for label, source in (("standard", "standard" if r["market"] == "stock" else "Base"),
                              ("stress", "stress" if r["market"] == "stock" else "Stress")):
            matching = [v for v in starts if key(v) == (r["market"], r["span"], r["rule"], source)]
            assert ([v["closing"] for v in matching] or [""]) == [r[label]]
    assert len(pairs) == 17 and sum(bool(r["stress"]) for r in pairs) == 13
    for row in starts+later:
        ledger = paths[key(row)]
        changes = [v for k, v in ledger.items() if row["start"] <= k <= row["end"]]
        initial = CAP+sum(v for k, v in ledger.items() if k < row["start"])
        end = initial + sum(changes)
        assert len(changes) == 12 and fmt(initial) == row["opening"] and fmt(end) == row["closing"]
        assert fmt(sum(changes)) == row["gain"] and fmt(min(changes)) == row["weakest_change"]
        assert sum(v < 0 for v in changes) == int(row["losing"])
        assert sum(v >= 4000*SCALE for v in changes) == int(row["individual_4000_months"])
        assert int(row["gain_ge_48000"]) == (sum(changes) >= 48000*SCALE)
        assert int(row["ending_ge_88000"]) == (end >= 88000*SCALE)
        if "target_met" in row:
            year16 = CAP + sum(list(ledger.values())[:16])
            assert initial == CAP and int(row["target_met"]) == (end >= 88000*SCALE)
            assert row["month16"] == fmt(year16) and int(row["month16_ge_104000"]) == (year16 >= 104000*SCALE)
            if row["market"] == "crypto":
                cash, held = exposure[key(row), sorted(ledger)[15]]
                assert (held == 3) == (row["month16_kind"] == "mark")
                if not held:
                    assert fmt(exact(cash)) == fmt(year16)
    both = defaultdict(list)
    for row in later:
        both[(row["market"], row["span"], row["rule"], row["start"])].append(row)
    assert len(both) == 763 and all(len(fees)==2 for fees in both.values())
    joint = [k for k, fees in both.items() if all(f["gain_ge_48000"]==f["ending_ge_88000"]=="1" for f in fees)]
    assert sorted(k[2] for k in joint) == ["Fixed"]*9 + ["Hold"]*32
    assert sum(int(r["target_met"]) for r in starts) == 0
    winners = [r for r in starts if r["month16_ge_104000"] == "1"]
    assert {key(r) for r in winners} == {("crypto","Long",s,f) for s in ("Hold","Fixed") for f in ("Base","Stress")}
    assert sum(int(r["individual_4000_months"])>0 for r in starts) == 14
    print("Verified 34 first years, 34 month-16 balances, 13 matched starts, 763 paired continuing periods.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    check()
