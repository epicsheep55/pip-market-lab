"""Post-score checks on the independent ledger, without updating any trading decisions."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from reproduce import digest, save_json

assert __debug__ and sys.version_info[:2] == (3, 12)
details_raw = (ROOT.parent / "Details.json").read_bytes()
details = json.loads(details_raw)
assert details["receipt_sha256"] == digest((ROOT.parent / "Receipt.json").read_bytes())
sales = (ROOT / "sales.json").read_bytes()
assert digest(sales) == json.loads((ROOT / "account_checks.json").read_bytes())["sales_sha256"]
ledger = json.loads(sales)
checks = {}
for item in details["windows"]:
    window = item["window"]
    trades = [r for r in ledger if r["case"] == "standard" and r["window"] == window]
    assert len(trades) == item["sales"] and all(r["stake"] == 620000 for r in trades)
    # For every possible last sale, optimize over all compatible preceding sales.
    intervals = sorted((t["decision"] - 1_200*3_600, t["sale"]) for t in trades)
    best = []
    for i, (a,b) in enumerate(intervals):
        assert a < b
        best.append(1 + max((best[j] for j in range(i) if intervals[j][1] < a), default=0))
    chosen = set(item["chosen_decision_times"])
    witness = [s for s in intervals if s[0]+1_200*3_600 in chosen]
    assert max(best) == item["max_disjoint_lookback_to_sale"] == len(chosen) == len(witness)
    assert all(b < a for (_,b),(a,_) in zip(witness, witness[1:]))
    gross = sum(t["gross_pnl"] for t in trades)
    assert gross == item["gross"] and gross-6200*len(trades) == item["net_after_fixed_alone"]
    # Reassemble the two cash legs and check every integer charge up to the first failure.
    def net(fee):
        return sum(t["sale_credit"] + 3100 - t["stake"] - 2*fee for t in trades)
    assert net(0) == item["net_before_fixed_at_20bp_each_way"] and net(3100) == item["net"]
    fee = 0
    while net(fee) > 0:
        fee += 1
    cap = fee-1 if fee else None
    assert cap == item["max_fixed_per_leg_for_strict_gain_at_20bp"]
    checks[window] = {
        "max_non_overlapping": max(best),
        "highest_profitable_integer_charge_per_leg": cap,
        "net_at_cap": net(cap) if cap is not None else None,
        "first_nonprofitable_charge": fee, "net_at_first_nonprofitable": net(fee),
    }
assert set(checks) == {"full","explore","validation","later"}
evidence = {"windows": checks, "details_sha256": digest(details_raw),
            "review_script_sha256": digest(Path(__file__).read_bytes()), "mismatches": 0}
print(save_json("diagnostics.json", evidence), evidence)
