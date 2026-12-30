"""Create the offline PIP-282 comparison directly from the frozen ledgers."""
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys

D = Path(__file__).resolve().parent
P = D.parent
CASES = {
    "original": ("2017-01", "standard", "base"),
    "stress": ("2017-01", "stress", "base"),
    "zero": ("2017-01", "zero", "base"),
    "omit_full": ("2017-01", "standard", "omit_full"),
    "omit_partial": ("2017-01", "standard", "omit_partial"),
    "delay": ("2017-01", "standard", "delay"),
    "interruption": ("2017-01", "standard", "interruption"),
    "gap_down": ("2017-01", "standard", "gap_down"),
    "flat_gap": ("2017-01", "standard", "flat_gap"),
    "reset": ("2021-01", "standard", "base")
}
BY_CASE = {v: k for k, v in CASES.items()}
STATS = ("supplied", "fees", "full_available", "available_shortfall", "paid", "allocated", "released",
         "pending", "available_excess", "gain", "average_gain", "spending_phase_gain", "final_cash",
         "drawdown", "worst_rolling_gain", "spend_max_below_principal", "spending_months", "total_earned",
         "external_spent", "full_from_current", "start_spending_cash")
EFFECTS = ("gain_difference", "fees_saved", "gap_gross_difference", "other_gross_difference",
           "allocation_difference", "final_cash_difference", "shortfall_reduction")
MONTHLY = ("closing", "paid", "released", "allocated", "gain", "external_spent")
TIME = ("full_of_54", "all_gap", "free_final_cash")


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def key(r):
    scenario = BY_CASE.get((r["start"], r["cost"], r["scenario"]))
    if scenario and r["fund"] != "CASH":
        return "_".join((r["fund"], r["contribution"], scenario))


def capture():
    source = json.loads((P/"Summary.json").read_bytes())
    timing = json.loads((P/"close_risk/Summary.json").read_bytes())
    for file in ("Accounts.csv", "Months.csv", "Pairs.csv"):
        check(digest(P/file) == source["files"][file], "main input changed")
    check(digest(P/"close_risk/Accounts.csv") == timing["hashes"]["Accounts.csv"], "timing input changed")
    out = {}
    for r in rows(P/"Pairs.csv"):
        k = key(r)
        if k:
            check(k not in out, "second pair")
            out[k] = {f: float(r[f]) for f in EFFECTS}
            out[k]["omit"] = [r["omitted_from"], r["omitted_to"]]
    for r in rows(P/"Accounts.csv"):
        k, policy = key(r), r["policy"]
        if k and policy in ("partial", "full"):
            check(policy not in out[k], "second account")
            out[k][policy] = {f: float(r[f]) for f in STATS}
            out[k][policy]["months"] = []
    for r in rows(P/"Months.csv"):
        k, policy = key(r), r["policy"]
        if k and policy in ("partial", "full") and r["spending"] == "1":
            # Read only derived USD balances and calendar dates. No historical price table is embedded.
            out[k][policy]["months"].append([r["month"], *(round(float(r[f]), 7) for f in MONTHLY), r["release_day"]])
    for r in rows(P/"close_risk/Accounts.csv"):
        k = "_".join((r["fund"], r["monthly_income"], "original"))
        out[k].setdefault("timing", {})[r["method"]] = {f: float(r[f]) for f in TIME}
    check(len(out) == 90, "display count")
    for k, group in out.items():
        f, p = group["full"], group["partial"]
        n = int(f["spending_months"])
        check(len(f["months"]) == len(p["months"]) == n, "calendar length")
        check([r[0] for r in f["months"]] == [r[0] for r in p["months"]], "same intervals")
        check(f["months"][0][3] == p["months"][0][3] == 0, "first release")
        for a in (f, p):
            for index, col in ((2, "paid"), (3, "released"), (4, "allocated"), (5, "spending_phase_gain")):
                check(abs(sum(r[index] for r in a["months"]) - a[col]) < .00001, (k, col))
            check(abs(a["final_cash"] - a["months"][-1][1]) < .00001, "endpoint")
            check(abs(a["paid"] + a["available_shortfall"] - n*4000) < .00001, "bills")
            check(abs(a["released"] + a["pending"] - a["allocated"]) < .00001, "transfers")
        if "timing" in group:
            check(group["timing"]["exact"]["full_of_54"] == p["full_available"], "timing count")
            check(abs(group["timing"]["exact"]["all_gap"] - p["available_shortfall"]) < .00001, "timing dollars")
    return out


def render():
    material = capture()
    js_data = json.dumps(material, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    source = (D/"Compare.template").read_text(encoding="utf-8")
    check(source.count("@@DATA@@") == 1, "template")
    raw = source.replace("@@DATA@@", js_data).encode()
    destination = P/"Compare.html"
    check(destination.resolve() == destination, "display target")
    if destination.exists() and destination.read_bytes() != raw:
        changed = D / ("previous-" + digest(destination)[:12] + ".html")
        if not changed.exists():
            changed.write_bytes(destination.read_bytes())
    destination.write_bytes(raw)
    print(len(material), "display pairs", sum(len(g["full"]["months"]) for g in material.values()),
          "matched spending months", digest(destination))


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    render()
