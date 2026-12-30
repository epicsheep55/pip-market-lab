"""PIP-375. Reconcile only original reference terms in the pinned PIP-355 rows."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

PIN = "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"


def check(rows):
    assert __debug__ and type(rows) is list and len(rows) == 179
    encoded = json.dumps(rows, indent=2, sort_keys=True, allow_nan=False) + "\n"
    assert sha256(encoded.encode("utf-8")).hexdigest() == PIN
    verified = [r for r in rows if r["quote_reason"] == "verified"]
    assert len(verified) == 17
    assert all(r["macro"] is False and r["veto"] is True for r in verified)
    priced = [r for r in rows if r["quote"] is True]
    assert len(priced) == 1 and priced[0] in verified
    r = priced[0]
    assert r["i"] == 132 and r["macro_reason"] == r["inferred"] == "cost"
    assert r["principal"] == r["amount"] == 500000
    assert r["fee"] == 30000 and r["back"] == 482295
    # Minimum after both reference charges must reach 95% of the exact principal.
    net_required = r["principal"] - r["principal"] // 20
    net_minimum = r["back"] - 2 * r["fee"]
    assert r["threshold"] == net_required + 2 * r["fee"] == 535000
    shortfall = net_required - net_minimum
    assert shortfall == r["threshold"] - r["back"] == 52705
    assert 20 * net_minimum < 19 * r["principal"]
    unpriced = [x for x in verified if x["quote"] is False]
    assert len(unpriced) == 16
    assert all(x["amount"] is x["back"] is x["ceiling"] is None
               and x["macro_reason"] == x["inferred"] == "route_impact"
               and x["side"] == "unknown" for x in unpriced)
    by_size = Counter(str(x["principal"]) for x in unpriced)
    assert by_size == {"500000": 7, "750000": 2, "820000": 7}
    return {
        "units": "micro_usdc", "verified_labels": len(verified), "usable": len(priced),
        "unpriced_route_impact": len(unpriced), "unpriced_by_principal": dict(sorted(by_size.items())),
        "original_passes": 0, "original_cost_failures": 1,
        "comparison": {"row_i": r["i"], "principal": r["principal"], "fee_per_leg": r["fee"],
                       "quoted_minimum": r["back"], "required_minimum": r["threshold"],
                       "net_minimum": net_minimum, "required_net": net_required,
                       "shortfall": shortfall, "clears_original": net_minimum >= net_required},
    }


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[3] / "steps/window/Rows.json"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == PIN
    print(json.dumps(check(json.loads(raw)), sort_keys=True))
