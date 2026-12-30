"""PIP-375. Compare reported principal and retained quote size on frozen rows only."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def check(rows):
    assert __debug__ and type(rows) is list and len(rows) == 179
    assert [r["i"] for r in rows] == list(range(len(rows)))
    assert all(type(r["quote"]) is bool and type(r["principal"]) is int for r in rows)
    market = lambda r: (r["asset"], r["pool"])
    verified = [r for r in rows if r["quote_reason"] == "verified"]
    fallback = [r for r in verified if not r["quote"]]
    usable = [r for r in rows if r["quote"]]
    assert (len(verified), len(fallback), len(usable)) == (17, 16, 1)
    assert all(r["amount"] is None and r["back"] is None and r["inferred"] == "route_impact"
               for r in fallback)
    assert all(r["veto"] is True and r["macro"] is False for r in verified)
    assert all(r["migration"] is True and r["rug"] is True and r["same_pool"] is True
               and r["same_mint"] is True for r in verified)
    u, = usable
    assert u in verified and u["i"] == 132 and u["amount"] == u["principal"] == 500000
    assert u["back"] == 482295 < u["threshold"] == 535000 and u["macro_reason"] == "cost"
    amounts = Counter(r["principal"] for r in fallback)
    assert amounts == {500000: 7, 750000: 2, 820000: 7}
    same_size = [r for r in fallback if r["principal"] == u["amount"]]
    same_fee = [r for r in same_size if r["fee"] == u["fee"]]
    same_market = [r for r in fallback if market(r) == market(u)]
    same_both = [r for r in same_market if r["principal"] == u["amount"]]
    quoted_matches = [r for r in fallback if r["amount"] == u["amount"]]
    # The initial assertion "not same_market" failed. It missed row 167,
    # which matches the market at a different principal. Preserve that distinction.
    assert len(same_market) == 1 and not same_both and not quoted_matches
    assert same_market[0]["i"] == 167 and same_market[0]["principal"] == 820000
    assert same_market[0]["at"] > u["at"]
    assert len({market(r) for r in fallback}) == 6
    assert len({market(r) for r in same_size}) == 4
    assert len(same_fee) == 3 and len({market(r) for r in same_fee}) == 2
    before = sum(r["at"] < u["at"] for r in same_size)
    after = sum(r["at"] > u["at"] for r in same_size)
    assert (before, after) == (5, 2)

    # Check the broader market group separately to avoid overstating "no match".
    peers = [r for r in rows if market(r) == market(u) and r["i"] != u["i"]]
    peers_at_size = [r for r in peers if r["principal"] == u["amount"]]
    assert len(peers) == 5 and len(peers_at_size) == 3
    reasons = Counter(r["quote_reason"] for r in peers_at_size)
    assert reasons == {"impact": 2, "no_sale": 1}
    assert all(r["at"] > u["at"] and r["amount"] is None and r["back"] is None
               and not r["quote"] for r in peers_at_size)
    return {
        "window_rows": len(rows), "verified_rows": len(verified), "usable_rows": len(usable),
        "usable_row": u["i"], "usable_principal_micro": u["principal"],
        "usable_quoted_micro": u["amount"], "usable_sale_minimum_micro": u["back"],
        "required_minimum_micro": u["threshold"], "verified_fallback_rows": len(fallback),
        "fallback_markets": len({market(r) for r in fallback}),
        "fallback_principal_micro_counts": {str(k): v for k, v in sorted(amounts.items())},
        "fallback_missing_quote_amount": sum(r["amount"] is None for r in fallback),
        "fallback_same_principal": len(same_size),
        "fallback_same_principal_markets": len({market(r) for r in same_size}),
        "fallback_same_principal_before": before, "fallback_same_principal_after": after,
        "fallback_same_principal_and_fee": len(same_fee),
        "fallback_same_market": len(same_market), "fallback_same_market_and_principal": len(same_both),
        "fallback_same_market_row": same_market[0]["i"],
        "fallback_same_market_principal_micro": same_market[0]["principal"],
        "fallback_confirmed_quote_amount_matches": len(quoted_matches),
        "other_same_market_rows": len(peers), "other_same_market_and_principal": len(peers_at_size),
        "other_same_market_and_principal_reasons": dict(reasons),
        "verified_macro_yes": sum(r["macro"] for r in verified), "approval_granted": False,
    }


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[3] / "steps/window/Rows.json"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"
    print(json.dumps(check(json.loads(raw)), sort_keys=True))
