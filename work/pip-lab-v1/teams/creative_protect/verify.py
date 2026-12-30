"""Reconcile independently generated evidence and audit PIP-168 cash differences."""
import csv
from datetime import datetime, UTC
from decimal import Decimal as D
from pathlib import Path
import hashlib
import io
import json
import sys


ROOT = Path(__file__).resolve().parent
RULES = {"half": 2, "three_quarters": 3}


def fetch(name):
    with (ROOT / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def digest(filename):
    return hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()


def as_json(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()


def as_csv(rows):
    target = io.StringIO(newline="")
    w = csv.DictWriter(target, list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return target.getvalue().encode()


def index(rows, keys):
    table = {tuple(r[k] for k in keys): r for r in rows}
    assert len(rows) == len(table), ("duplicate", keys)
    return table


def reconcile(ours, source, keys, mapping):
    other = fetch(source)
    lhs, rhs = index(ours, keys), index(other, keys)
    assert lhs.keys() == rhs.keys(), (source, lhs.keys() ^ rhs.keys())
    for key, row in rhs.items():
        for name, value in row.items():
            if name in ("exit", "reason"):
                value = {"": "none", "profit": "protect"}.get(value, value)
            ours = lhs[key][mapping.get(name, name)]
            assert ours == value, (source, key, name, ours, value)
    return dict(source=source, rows=len(other), fields=len(other) * len(other[0]),
                columns=list(other[0]))


def match():
    days, sales, pairs = fetch("Daily.csv"), fetch("Trades.csv"), fetch("Paired.csv")
    main = [r for r in days if r["delay"] == "1"]
    variant = [r for r in days if r["rule"] in RULES]
    lots = [r for r in sales if r["rule"] in RULES]
    assert (len(main), len(variant), len(lots)) == (8520, 8520, 96)
    requests, pending = {}, {}
    for d in variant:
        key = d["case"], d["rule"], d["delay"]
        assert int(d["pending_at_open"]) == int(key in pending)
        if d["exit"] != "none" and key in pending:
            trigger, rebound = pending.pop(key)
            requests[key + (trigger,)] = rebound
        if int(d["request_at_close"]):
            assert key not in pending
            pending[key] = (d["date"], 0)
        elif key in pending:
            trigger, rebound = pending[key]
            assert 0 < int(d["held_at_close"])
            trade = next(t for t in lots if (t["case"], t["rule"], t["delay"], t["trigger_date"]) == key + (trigger,))
            above = 4 * int(d["close_net"]) > RULES[d["rule"]] * int(trade["trigger_peak"])
            pending[key] = (trigger, rebound + int(above))
        d["pending"] = str(int(key in pending))
        d["rebound"] = str(pending.get(key, ("", 0))[1])
    assert not pending
    for t in lots:
        k = t["case"], t["rule"], t["delay"], t["trigger_date"]
        t["rebound_close"] = str(requests.pop(k)) if t["trigger_date"] else ""
        t["canceled"] = str(int(bool(t["trigger_date"]) and t["reason"] != "protect"))
    assert not requests
    keys = ("case", "rule")
    return [
        reconcile(main, "reproduction/Daily.csv", keys + ("date",),
                  {"best_net": "best_close_net", "requested": "request_at_close"}),
        reconcile([r for r in sales if r["delay"] == "1"], "reproduction/Trades.csv",
                  keys + ("entry_date",), {"best_prior_close": "best_close_net", "requested_on": "trigger_date"}),
        reconcile([r for r in pairs if r["delay"] == "1"], "reproduction/Paired.csv",
                  keys + ("entry_date",), {"variant_exit": "candidate_exit", "difference": "change"}),
        reconcile(variant, "timing/Daily.csv", keys + ("delay", "date"), {}),
        reconcile(lots, "timing/Trades.csv", keys + ("delay", "entry_date"),
                  {"settled": "balance_after", "trigger_best": "trigger_peak", "trigger_gain": "trigger_net"})
    ]


def comparative_audit():
    trades = [r for r in fetch("Trades.csv") if r["delay"] == "1"]
    by = index(trades, ["case", "rule", "entry_date"])
    pairs = [r for r in fetch("Paired.csv") if r["delay"] == "1"]
    fees, paths = [], {}
    for rule in RULES:
        rows = []
        for s in trades:
            if s["case"] != "standard" or s["rule"] != rule:
                continue
            t = by[("stress", rule, s["entry_date"])]
            assert t["entry_price"] == s["entry_price"]
            basis = D(s["entry_price"])
            raw = D(s["exit_price"]) * 620000
            assert int(raw * D(".998")**2 / basis) - 626200 == int(s["net"])
            stressed = int(raw * D(".995")**2 / basis) - 632400
            actual = int(t["net"])
            rows.append(dict(rule=rule, entry_date=s["entry_date"], standard_exit=s["exit_date"],
                             stress_exit=t["exit_date"], standard_net=int(s["net"]),
                             stress_on_standard_exit=stressed, actual_stress_net=actual,
                             fee_effect=stressed - int(s["net"]), exit_change_effect=actual - stressed))
        assert len(rows) == 12
        fees.extend(rows)
        paths[rule] = {"cost_decomposition": {n: sum(x[n] for x in rows) for n in
                       ("standard_net", "stress_on_standard_exit", "actual_stress_net", "fee_effect", "exit_change_effect")}}
        paths[rule]["cost_decomposition"]["dates_changed"] = sum(x["standard_exit"] != x["stress_exit"] for x in rows)
        for case in ("standard", "stress"):
            sales = [r for r in trades if (r["case"], r["rule"]) == (case, rule)]
            p = [r for r in pairs if (r["case"], r["rule"]) == (case, rule)]
            winners = [r for r in p if int(r["base_net"]) > 0]
            losers = [r for r in p if int(r["base_net"]) < 0]
            best = max(p, key=lambda r: int(r["base_net"]))
            assert len(p) == len(winners) + len(losers) == 12
            requested = [r for r in sales if r["reason"] == "protect"]
            paths[rule][case] = dict(
                earned_on_base_winners=sum(int(r["change"]) for r in winners),
                earned_on_base_losers=sum(int(r["change"]) for r in losers),
                losses_flipped=sum(int(r["candidate_net"]) > 0 for r in losers),
                best_base_entry=best["entry_date"],
                effect_on_best_base_lot=int(best["change"]),
                relative_excluding_best_base_entry=sum(int(r["change"]) for r in p if r != best),
                candidate_net_excluding_best_base_entry=sum(int(r["candidate_net"]) for r in p if r != best),
                protection_exits=len(requested),
                below_requested_fraction=sum(4 * int(r["net"]) < RULES[rule] * int(r["trigger_peak"]) for r in requested),
                protection_exits_losing=sum(int(r["net"]) < 0 for r in requested))
    return paths, fees


def verify_summary():
    s = json.loads((ROOT / "Summary.json").read_bytes())["costs"]
    r = json.loads((ROOT / "reproduction/Summary.json").read_bytes())
    periods = index([p for p in fetch("Periods.csv") if p["delay"] == "1"], ("case", "rule", "year"))
    fields = 0
    for case, rules in r.items():
        for rule, their in rules.items():
            ours = s[case][rule]
            for oth, own in [("best", "largest_gain"), ("final", "ending"), ("net", "net"),
                             ("excluding_best_net", "without_best"), ("cost", "cost"), ("sales", "closed"),
                             ("drawdown_pct", "max_drawdown_pct"), ("requested", "request_at_close"),
                             ("wins", "wins"), ("exits_unpriced", "missing_exits"),
                             ("entries_unpriced", "missing_entries"), ("exposed", "exposed")]:
                assert their[oth] == ours[own], (case, rule, own, their[oth], ours[own])
                fields += 1
            for year, row in their["years"].items():
                p = periods[case, rule, year]
                for a, b in [("settled", "settled_change"), ("value", "value_change"), ("sales", "sales")]:
                    assert row[a] == int(p[b]), (case, rule, year, a, row[a], p[b])
                    fields += 1
            if rule in RULES:
                assert ours["paired"]["improvement_without_best"] == their["without_best_improvement"]
                assert ours["paired"]["incremental_net"] == their["paired_improvement"]
                assert not ours["passed"] and not ours["tests"]["full"] and not ours["tests"]["above_cash_and_hold_without_best"]
                fields += 2
    return fields


def run(mode):
    assert sys.version_info[:2] == (3, 12) and __debug__ and mode in ("build", "check")
    comparison = match()
    summary_fields = verify_summary()
    paths, fees = comparative_audit()
    files = {"FeeEffects.csv": as_csv(fees), "Audit.json": as_json(paths)}
    receipt = {"task": "PIP-168", "comparisons": comparison, "summary_and_period_fields": summary_fields,
               "checksums": {f: digest(f) for f in ["Freeze.json", "Methods.json", "AuditPlan.md",
                                                     "replay.py", "verify.py", "Daily.csv", "Trades.csv",
                                                     "Paired.csv", "Periods.csv", "Summary.json",
                                                     "reproduction/Receipt.json", "timing/Receipt.json"]}}
    receipt["checksums"].update({str(c["source"]): digest(c["source"]) for c in comparison})
    receipt["checksums"].update({f: hashlib.sha256(data).hexdigest() for f, data in files.items()})
    receipt["utc"] = (datetime.now(UTC).isoformat() if mode == "build" else
                      json.loads((ROOT / "Verification.json").read_bytes())["utc"])
    files["Verification.json"] = as_json(receipt)
    for name, data in files.items():
        if mode == "build":
            with (ROOT / name).open("xb") as f:
                f.write(data)
        assert (ROOT / name).read_bytes() == data, name
    print(f"Reconciled {sum(r['fields'] for r in comparison):,} detailed and {summary_fields:,} summary fields")


if __name__ == "__main__":
    run(sys.argv[1])
