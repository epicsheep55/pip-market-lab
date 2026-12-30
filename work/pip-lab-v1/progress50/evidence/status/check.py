"""Display the four existing Readiness checks. No selection, forecasts or orders."""
import json
import sys
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
    raise SystemExit("Use Python 3.12 with -B")

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
BRIEF = LAB / "runs/brief29"
checks = []


def verify(name, condition):
    if not condition:
        raise ValueError(name)
    checks.append(name)


def load(path, expected):
    data = path.read_bytes()
    verify(str(path.relative_to(LAB)), sha256(data).hexdigest() == expected)
    return json.loads(data)


def display(ending, unresolved=0):
    if ending is None or unresolved:
        return {"status": "Unknown", "ending_usd": None, "net_cents": None}
    delta = ending - D(8)
    return {"status": "Met" if delta > 0 else "Missed",
            "ending_usd": str(ending), "net_cents": str(delta * 100)}


margin = BRIEF / "margin"
match = load(margin / "Agreement.json",
             "5ae1bdffe309f70264b18d6f51f38ddb4d972e514703717d9f6977c450b8872e")
summary, ledger, peer = [load(p, h) for p, h in zip(
    (margin / "Summary.json", margin / "Lots.json", LAB / "teams/small_margin/Result.json"),
    match["source_hashes"], strict=True)]


def settled(case, group):
    lots = ledger[case][group]
    totals = summary["costs"][case]
    reference = peer["cases"][case]
    if group == "passive":
        reference = reference["sol"]
    nets = [D(row[9]) - D(row[8]) for row in lots]
    end = D(8) + sum(nets)
    expected = totals["cash" if group == "active" else "passive"]
    verify(f"{group}, {case} extra microdollars per side",
           reference["unresolved"] is None and len(lots) == reference["count"]
           and end == D(expected) == D(reference["cash"])
           and all(row[3] and D(row[10]) == n for row, n in zip(lots, nets, strict=True)))
    return end, max(nets), len(lots)


base, best, sales = settled("0", "active")
stress, _, other_sales = settled("200", "active")
hold = settled("0", "passive")[0]
costly_hold = settled("200", "passive")[0]
verify("Sales are per replay", sales == other_sales == 266 and sales >= 100)
verify("Remove only best net sale", base - best == D(summary["costs"]["0"]["less_best"]))
verify("Original beats both comparisons", base > max(D(8), hold))
verify("Beating passive alone cannot show growth", costly_hold < stress < 8)
verify("Both setbacks reverse the sign", display(base)["status"] == "Met"
       and display(stress)["status"] == display(base - best)["status"] == "Missed")

resale = BRIEF / "resale"
agreement = load(resale / "Agreement.json",
                 "27698b777997f168f5c6df459b76661c885fa2a118625a167838a84c1384d2f2")
coverage = load(resale / "Coverage.json", agreement["sources"]["Coverage.json"])
inside = coverage["counts"]["within"]
verify("Same seven observations lack a usable exit in both windows",
       agreement["match"] and inside["count"] == 7 and inside["periods"] == {
           "15-30": {"absent": 1, "larger": 1, "later_quote": 5},
           "45-55": {"absent": 2, "later_quote": 5}})
verify("Cash ties miss the strict target", display(D(8))["status"] == "Missed")
verify("No rounding into a pass", display(D("7.9999"))["status"] == "Missed"
       and display(D("8.0001"))["status"] == "Met")
verify("No open balance substituted for an exit",
       display(base, 1) == display(None) == {"status": "Unknown", "ending_usd": None, "net_cents": None})

record = {
    "scope": "Original historical replay, 2025-08-01 through 2026-12-27 UTC",
    "target": "Settled simulated USD above 8 after costs",
    "sales_per_replay": sales,
    "cash_usd": "8",
    "original": {**display(base), "passive_sol_usd": str(hold)},
    "extra_0.0002_usd_each_side": {**display(stress), "passive_sol_usd": str(costly_hold)},
    "remove_best_only": display(base - best),
    "unseen_executable_replication": display(None),
    "separate_quote_study": {"observations": inside["count"], "usable_exits": 0, "profit": None},
    "verification_checks": checks,
}
rendered = json.dumps(record, indent=2) + "\n"
if sys.argv[1:] == ["save"]:
    with (HERE / "Status.json").open("x", encoding="utf-8", newline="\n") as out:
        out.write(rendered)
if (HERE / "Status.json").read_text(encoding="utf-8") != rendered:
    raise ValueError("Saved display differs from reconstructed evidence")
print(f"{len(checks)} checks passed. Saved display agrees.")
