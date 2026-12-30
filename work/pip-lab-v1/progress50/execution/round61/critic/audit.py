"""PIP-429. A reverse-leg lot is absent from a stripped quote summary."""
from copy import deepcopy
import json


def changed_reverse(trace, delta):
    """Change the sale request and response consistently. Keep the buy untouched."""
    witness = deepcopy(trace)
    first = witness["candidates"][0]
    buy, sale = (witness["events"][first[k]] for k in ("buy", "sale"))
    bought, sold = (json.loads(e["body"]) for e in (buy, sale))
    lot = int(bought["otherAmountThreshold"])
    initial = sold["routePlan"][0]["swapInfo"]
    assert first["tokens"] == sale["raw"] == int(sold["inAmount"]) == int(initial["inAmount"]) == lot
    assert lot == 992600 and abs(delta) == 1
    sale["raw"] = lot + delta
    initial["inAmount"] = sold["inAmount"] = str(sale["raw"])
    sale["body"] = json.dumps(sold, separators=(",",":")).encode("ascii")
    assert first == trace["candidates"][0] and buy == trace["events"][first["buy"]]
    assert int(sold["otherAmountThreshold"]) == first["back"]
    return witness


def swaps(trace):
    """Vary one material comparison dimension while preserving each leg's shape."""
    t = deepcopy(trace)
    a,b = t["candidates"][:2]
    for field in ("mint","pool"):
        a[field], b[field] = b[field], a[field]
    for phase in ("buy","sale"):
        x,y = (t["events"][c[phase]] for c in (a,b))
        for field in ("body","src","dst"):
            x[field], y[field] = y[field], x[field]
    yield "identity", t
    t = deepcopy(trace)
    # Preserve 2100 ms spacing and every arrival latency. Only the first pair
    # changes its internal interval. Its own sale starts one millisecond later.
    for e in t["events"][1:]:
        e["start_ms"] += 1
        e["end_ms"] += 1
    yield "sale_time", t
    t = deepcopy(trace)
    c = t["candidates"][0]
    sale = t["events"][c["sale"]]
    receipt = json.loads(sale["body"])
    out = int(receipt["outAmount"]) + 1
    new_min = (9926*out + 9999)//10000
    assert new_min == c["back"] + 1
    receipt["routePlan"][-1]["swapInfo"]["outAmount"] = receipt["outAmount"] = str(out)
    receipt["otherAmountThreshold"] = str(new_min)
    sale["body"] = json.dumps(receipt, separators=(",",":")).encode("ascii")
    c["back"] = new_min
    yield "sale_minimum", t


def check(fixture, seal, examine):
    clean = fixture()
    original_pin = seal(clean)
    count = 0

    def run(t, pin, bound):
        nonlocal count
        before = deepcopy(t)
        result = examine(t, pin)
        assert t == before and result["body_bound"] is bound
        assert result["live_authority"] is result["admissible"] is False
        assert result["official_credit"] == result["verified_trades"] == 0
        count += 1
        return result

    initial = run(clean, original_pin, True)
    assert initial["kept"] is initial["emitted"] is True
    assert initial["copied_vote"] == initial["emitted_vote"] == "YES"

    bad = changed_reverse(clean, -1)
    run(bad, original_pin, False)
    wrong = run(bad, seal(bad), False)
    assert wrong["kept"] is wrong["emitted"] is False
    assert wrong["copied_vote"] == initial["copied_vote"]
    assert wrong["emitted_vote"] == "NO"
    controls = {}
    for key, replacement in swaps(clean):
        run(replacement, original_pin, False)
        r = run(replacement, seal(replacement), False)
        assert r["kept"] is True, key
        controls[key] = {"strict_retained":r["kept"], "emitted":r["emitted"],
                         "original_summary_bound":r["body_bound"]}

    # Re-read only to detect state leakage. Neither read establishes origin.
    assert run(clean, original_pin, True) == initial
    return {"cases":count, "reverse_delta":-1, "unchanged_summary_yes":True,
            "full_pair_emitted_for_wrong_lot":False, "fresh_controls":controls,
            "official_credit":0, "live_authority":False,
            "limit":"Rebinding a hypothetical trace tests internal consistency only."}
