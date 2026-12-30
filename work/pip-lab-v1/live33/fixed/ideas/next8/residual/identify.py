"""Separate conditional input mappings from an observed size match. No rescaling."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
EIGHT = HERE.parents[1] / "eight"
SEAL = "f75d5dbeea6e0d7d108b09cc8f949c5ccd3fd7e1806f0d45e71673f30d9777ac"


def check():
    helper = runpy.run_path(str(HERE / "coverage.py"))
    read = helper["read"]
    agree = read(helper["SOURCE"]/"Agreement.json", helper["AGREE"])
    rows = read(helper["SOURCE"]/"Rows.json", agree["projection"])
    inputs = read(EIGHT/"Sources.json", SEAL)
    cases = read(EIGHT/"lead/Result.json", inputs["lead/Result.json"])
    assert cases["synthetic"] is True and not cases["ballots"] and not cases["price_requests"]
    features, possibilities, target = set(), defaultdict(set), set()
    for case in cases["cases"].values():
        features.update(case["features"])
        plans = case["plans"]
        new = plans["balance_no_pause/eight"]
        assert new["equity_micro"] == 8000000 and new["cash_micro"] == 7400000
        target.add(new["amount_raw"])
        for profile in ("fixed/reference", "balance_no_pause/reference"):
            old = plans[profile]
            assert old["equity_micro"] == old["cash_micro"] == 10000000
            possibilities[(old["amount_raw"], old["gas_micro"])].add(new["amount_raw"])
    assert all(features.isdisjoint(row) for row in rows)
    assert all(set(row).isdisjoint({"risk_mode","capital_exact","equity","cash","reference_only"})
               for row in rows)
    assert target == {400000, 600000, 800000}
    observed = {(r["principal"],r["fee"]) for r in rows}
    seen_sizes = {r["principal"] for r in rows}
    assert not seen_sizes.intersection(target)
    assert observed - set(possibilities) == {(820000, 20000)}
    # A possible match under a specified synthetic frame is not an observation.
    conditional = [[p, fee, sorted(possibilities.get((p,fee),()))] for p,fee in sorted(observed)]
    assert conditional == [[500000,20000,[400000]], [500000,30000,[400000]],
                           [750000,20000,[600000]], [820000,20000,[]]]
    last, changes = {}, []
    for row in rows:
        key = (row["asset"], row["pool"])
        old = last.get(key)
        if old and old["fee"] == row["fee"] and old["principal"] != row["principal"]:
            changes.append([old["i"],row["i"],old["principal"],row["principal"],row["fee"]])
        last[key] = row
    assert changes[0] == [4, 13, 500000, 750000, 20000]
    assert len(changes) == 10
    return {"archive_sha256": agree["projection"], "sealed_eight_sha256": SEAL,
            "sealed_examples_sha256": inputs["lead/Result.json"],
            "absent_sizing_features": sorted(features),
            "conditional_only_columns": ["observed_principal", "fee_per_leg", "paired_eight_raw_in_examples"],
            "conditional_only": conditional, "size_intersection_raw": sorted(seen_sizes.intersection(target)),
            "same_market_same_fee_changes": len(changes),
            "witness_columns": ["earlier_i","next_i","earlier_principal","next_principal","same_fee"],
            "first_witness": changes[0], "identifiable_historical_target": None}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Identity.json").read_bytes()):
        raise SystemExit("Conditional size proof changed")
    print("PASS", result["first_witness"], "matching sizes", result["size_intersection_raw"])
