"""Compare frozen independent outputs with published study output files only."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from account import WINDOWS, CHARGES
from reproduce import digest, save_json

STUDY = ROOT.parent
EXPECTED = "a40aea40bbf5ec8aa896dfc3fec7fa5060bd71719bf8035650dbd1cf3f815b62"
assert __debug__ and sys.version_info[:2] == (3, 12)


def load(path):
    return json.loads(path.read_bytes())


def read(name):
    with (STUDY/name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fields(value):
    return sum(fields(v) for v in value.values()) if isinstance(value, dict) else 1


assert digest((ROOT/"account_checks.json").read_bytes()) == EXPECTED
acct = load(ROOT/"account_checks.json")
receipt = load(STUDY/"Receipt.json")
provenance = load(ROOT/"source_checks.json")
for path, expected in [
    (ROOT/"account.py", acct["script_sha256"]),
    (ROOT/"sales.json", acct["sales_sha256"]),
    (ROOT/"source_checks.json", acct["source_check_sha256"]),
    (ROOT/"reproduce.py", provenance["script_sha256"]),
    (ROOT/"signals.json", provenance["independent_calendar_sha256"]),
    (STUDY/"Plan.md", provenance["plan_sha256"]),
] + [(STUDY/name, receipt["sha256"][name]) for name in ("Calendar.csv", "Sales.csv", "Results.json")]:
    assert digest(path.read_bytes()) == expected, path

signals = load(ROOT/"signals.json")
calendar = read("Calendar.csv")
assert len(calendar) == len(signals) == receipt["calendar_rows"]
assert len(signals) // 2 == receipt["unique_decision_times"]
assert list(calendar[0]) == provenance["calendar_columns"]
max_error = 0.0
for row, check in zip(calendar, signals, strict=True):
    for name, value in zip(row, check, strict=True):
        if name == "change24_pct" and value is not None:
            delta = abs(float(row[name]) - value)
            assert delta < 1e-12, (row, check)
            max_error = max(max_error, delta)
        else:
            assert row[name] == ("" if value is None else str(value)), (row, check)

ledger = load(ROOT/"sales.json")
export = read("Sales.csv")
assert len(export) == len(ledger) == receipt["repeated_scenario_sale_rows"]
def key(r):
    return r["window"], r["case"], int(r["decision"])
assert len(set(map(key, export))) == len(export)
for row, check in zip(sorted(export, key=key), sorted(ledger, key=key), strict=True):
    assert row == {k: str(v) for k, v in check.items()}, (row, check)

results = load(STUDY/"Results.json")
assert results["missing_hours"] == dict(BTC=0, ETH=0, SOL=0)
index = {(r["window"],r["case"]):r for r in results["paths"]}
assert len(index) == len(results["paths"]) == len(acct["paths"]) == 8
for data in acct["paths"]:
    w, mode = data["window"], data["case"]
    begin, end = WINDOWS[w]
    bp, fixed = CHARGES[mode]
    trades = [r for r in ledger if r["window"] == w and r["case"] == mode]
    periods = [(a,b) for a,b in zip(signals[::2], signals[1::2]) if begin <= a[0] < end]
    n_busy = sum(any(t["entry"] <= a[0] <= t["sale"] for t in trades) for a,b in periods)
    audit = data["audit"]
    costs = 2 * len(trades) * fixed
    check = {k: data[k] for k in ("window","case","sales","net","cash","closed_net","gross",
                                   "draw","wins","stops","boundaries","without_best","controls",
                                   "ordinary_or_stop")}
    check.update(
        left_utc=begin, end_exclusive_utc=end, unresolved=data["halted"],
        buy_debits=data["total_debit"], sale_credits=data["total_credit"],
        fixed=costs, other_cost=data["gross"] - data["net"] - costs, bp=bp, fee=fixed,
        first_entry=trades[0]["entry"], first_symbol=trades[0]["symbol"],
        gross_wins=sum(t["gross_pnl"] > 0 for t in trades), best=max(t["net_pnl"] for t in trades),
        by_symbol={coin: {"net": sum(t["net_pnl"] for t in trades if t["symbol"] == coin),
                          "sales": sum(t["symbol"] == coin for t in trades)} for coin in ("BTC","ETH")},
        audit=dict(both=sum(a[9] == b[9] == 1 for a,b in periods), bought=audit["purchases"],
                   busy=n_busy, decisions=audit["reviews"],
                   flat_no_choice=len(periods)-n_busy-audit["purchases"], late=0,
                   missing_history=sum(a[2]=="missing" for a,b in periods),
                   no_entry=audit.get("unfilled",0), positive_choice=audit["positive_picks"],
                   positive_while_busy=audit["blocked"], ranked=sum(a[2]=="ready" for a,b in periods),
                   too_small=audit.get("too_small",0), warmup=sum(a[2]=="warmup" for a,b in periods)))
    assert index[w,mode] == check, (index[w,mode], check)
decisions = []
for w in ("validation", "later"):
    normal, stress = index[w,"standard"], index[w,"stress"]
    checks = {"beats_cash": normal["net"] > 0,
              "beats_every_hold": normal["net"] > max(normal["controls"].values()),
              "complete": normal["unresolved"] is stress["unresolved"] is None,
              "enough_sales": normal["ordinary_or_stop"] >= 100,
              "positive_stress": stress["net"] > 0,
              "positive_without_best": normal["without_best"] > 0}
    decisions.append(dict(window=w, checks=checks, passes=all(checks.values())))
assert decisions == results["decision"] and results["passes"] == all(d["passes"] for d in decisions)

out = {
    "review_sha256": EXPECTED,
    "comparison_script_sha256": digest(Path(__file__).read_bytes()),
    "published_receipt_sha256": digest((STUDY/"Receipt.json").read_bytes()),
    "calendar_rows": len(calendar),
    "calendar_fields": len(calendar)*len(calendar[0]),
    "largest_24_hour_change_difference_percentage_points": max_error,
    "scenario_sale_rows": len(export),
    "sale_fields": len(export)*len(export[0]),
    "distinct_sale_times": len(set(row["sale"] for row in ledger)),
    "paths": len(index),
    "path_fields": sum(fields(v) for v in index.values()),
    "decision_fields": sum(fields(d) for d in decisions)+1,
    "missing_hours": results["missing_hours"],
    "research_filter_passed": results["passes"],
    "mismatches": 0,
}
print(save_json("comparison.json", out), out)
