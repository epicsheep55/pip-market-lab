"""PIP-408. Read only three frozen synthetic documents. No witness execution."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
PINS = {
    "evidence/round47/Template.json": "f918d1174d17e9b196ae9fc66814538fc86e81283091c9e84c8204a25c2561bc",
    "evidence/round47/Results.json": "6b05bd5351be48f0314f9fbde35d226b026afb3866cf266641b781337d21edc7",
    "execution/round49/Results.json": "aef6c1a80d13cbcf4183a69b83b86876bba9a2873f71e0c6b70adfb0fad239b0",
}


def load(path):
    raw = (LAB / path).read_bytes()
    assert sha256(raw).hexdigest() == PINS[path]
    return json.loads(raw)


def check():
    packet, proof, separate = map(load, PINS)
    assert proof["task"] == "PIP-392" and separate["issue"] == "PIP-394"
    assert proof["template"] == PINS["evidence/round47/Template.json"]
    assert packet["mode"] == proof["result"]["mode"] == "synthetic-only"
    assert proof["result"]["complete_hypothesis"] and not proof["result"]["trusted"]
    assert not proof["result"]["live_authority"] and proof["result"]["official_credit"] == 0
    assert proof["result"]["verified_trades"] == separate["verified_trades"] == 0
    assert separate["synthetic_only"] and not separate["live_authority"]

    b, saved = packet["body"], proof["example"]
    s, fee, t = b["handoff"]["screen"], b["fee_packet"], b["review_at"]
    buy, sale, summary = s["buy"], s["sale"], b["summary"]
    assert t == s["at"] == fee["validated_at"] == 1000 < fee["expires_at"]
    assert (t - s["migration_at"], t - buy["at"], t - sale["at"]) == (90, 60, 48)
    assert sale["at"] - buy["at"] == 12 and buy["expires_at"] is sale["expires_at"] is None
    assert buy["input_raw"] == fee["terms"]["principal"] == saved["principal"] == 500000
    assert buy["minimum_raw"] == sale["input_raw"] == fee["binding"]["lot"] == saved["minimum_token_raw"] == 993
    assert sale["minimum_raw"] == fee["terms"]["sale_minimum"] == saved["sale_minimum"] == 486374
    assert s["reference_only"] and not s["entered"] and not s["approved"]
    assert saved["votes_yes"] == 3 and saved["required_for_entry"] == 10
    assert summary["cap_met"] and summary["recovery_met"] and saved["debit"] == 501600
    assert saved["recovery_excluding_rent"] == 485174 and saved["rent_locked"] == 1000
    assert saved["change"] == summary["cash_change"] == -15826
    assert summary["break_even_sale"] == 502200 > sale["minimum_raw"]

    # Inspect every recorded minimum, without creating a new quote or fee pairing.
    values = Counter()
    for group in separate["examples"].values():
        assert set(group["minima"]) == set(group["retained"]) <= set(group["original"])
        for q in group["minima"].values():
            assert set(q) == {"token_units", "micro_usdc"}
            values[int(q["token_units"]), int(q["micro_usdc"])] += 1
    assert values == {(992600, 486374): 11, (992600, 516152): 2}
    assert values.total() == separate["retained"] == 13
    assert separate["existing_raw_pairs_recovered"] == separate["missing_promoted"] == 0
    matches = sum(count for (lot, _), count in values.items() if lot == sale["input_raw"])
    assert matches == 0
    return {
        "source_pins": len(PINS),
        "provisional": {"synthetic_review_s": t, "remaining_buy_age_margin_s": 0,
                        "lot_raw": 993, "minimum_micro_usdc": 486374,
                        "recovery_test_passed": True, "cash_change_micro_usdc": -15826},
        "detached": {"retained": values.total(), "same_minimum": 11, "higher_minimum": 2,
                     "matching_lot": matches},
        "missing": "No authenticated current observation, independent custody or same-lot evidence joining the archives. No rule-timed sale.",
        "admissible": False, "trusted": False, "official_credit": 0, "verified_trades": 0,
        "live_authority": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
