from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal as D
import csv
import json
from pathlib import Path
import runpy


module = runpy.run_path(str(Path(__file__).with_name("module.py")))
key = ("full", "kucoin", "0")


def sale(index, symbol, prices):
    d = datetime(2025, 8, 1) + timedelta(hours=30 * index)
    decision = d.strftime("%Y-%m-%dT%H:00Z")
    entry = (d + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00Z")
    row = dict(window="full", signal="kucoin", execution="kucoin", mode="daily", micro="0",
               units=".005", entry=entry, decision=decision, symbol=symbol, c2="98")
    row.update(zip(("c1", "o0", "c0", "o1"), map(str, prices)))
    row["marks"] = {h: dict(feed="kucoin", micro="0", horizon=str(h), units=".005",
                            entry=entry, decision=decision, symbol=symbol,
                            raw_exit=str(prices[-1] + 2), gross="0.010") for h in (1, 4, 12, 24)}
    return row


def run():
    rows = [
        sale(0, "ZEC", (100, 102, 101, 104)),   # Positive delay, negative within.
        sale(1, "SOL", (100, 101, 103, 102)),   # Opposite equal-sized jumps.
        sale(2, "ETH", (100, 100, 100, 101)),   # Flat within, positive delay.
        sale(3, "XRP", (100, 100, 100, 100)),   # No movement.
    ]
    groups = module["compare"](key, rows)
    json.dumps(groups, allow_nan=False)
    all_rows, zec, other = (groups[k] for k in ("all", "zec", "other"))
    assert [all_rows["n"], zec["n"], other["n"]] == [4, 1, 3]
    assert [D(all_rows[k]) for k in ("first_gap", "within", "last_gap", "delay")] == [
        D(".015"), D(".005"), D(".015"), D(".035")]
    assert [all_rows[k] for k in ("jumps", "both_jumps", "any_jump")] == [5, 2, 3]
    assert all_rows["sign_changes"] == 2 and all_rows["strict_reversals"] == 1
    assert not all_rows["sign_changed"] and zec["sign_changed"]
    assert module["compare"](key, [rows[1]])["all"]["boundary_total"] == "0.000"
    invalid = [rows + [rows[0]]]
    for name, value in (("entry", rows[1]["entry"]), ("c2", "0"), ("c1", "NaN"),
                        ("o0", "Infinity"), ("c0", "-1"), ("o1", "99"), ("units", "0")):
        invalid.append([dict(rows[0], **{name: value})])
    broken = deepcopy(rows[0])
    del broken["marks"][12]
    invalid.append([broken])
    broken = deepcopy(rows[0])
    broken["marks"][1]["entry"] = rows[1]["entry"]
    invalid.append([broken])
    for cohort in invalid:
        try:
            module["compare"](key, cohort)
        except ValueError:
            continue
        raise AssertionError("invalid interval accepted")
    print("4 synthetic paths verified and", len(invalid), "invalid cohorts rejected")
    basis = {}
    path = Path(__file__).resolve().parents[2] / "round35" / "Marks.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        for mark in csv.DictReader(stream):
            group = tuple(mark[k] for k in ("feed", "micro", "decision", "symbol"))
            values = basis.setdefault(group, {})
            assert mark["horizon"] not in values
            values[mark["horizon"]] = D(mark["units"]) * D(mark["raw_exit"]) - D(mark["gross"])
    assert len(basis) == 809
    assert all(set(v) == {"1", "4", "12", "24"} and len(set(v.values())) == 1 for v in basis.values())
    print("All four original marks imply one entry amount for each of 809 appointments")


if __name__ == "__main__":
    run()
