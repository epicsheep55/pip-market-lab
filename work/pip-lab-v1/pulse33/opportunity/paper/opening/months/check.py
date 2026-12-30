"""Descriptive gross upper bounds only. Never load a selection or decode news."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

ENTRY = Path(__file__).resolve().parents[4] / "operator/paper/Entry.json"
DIGEST = "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
CORE = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
STEP = 1_000_000


def run():
    payload = ENTRY.read_bytes()
    assert sha256(payload).hexdigest() == DIGEST
    # Only the pinned quote object is decoded. All remaining bytes stay opaque.
    anchor = b'"quotes": '
    assert payload.count(anchor) == 1
    text = payload.split(anchor, 1)[1].decode("utf-8")
    quotes, _ = json.JSONDecoder(parse_float=Decimal).raw_decode(text)
    assert set(quotes) == set(CORE) | {"TEVA", "SPY", "VNQ"}
    for r in quotes.values():
        assert all(type(r[k]) is int and 1 <= r[k] <= 10**9 for k in ("as", "bs"))

    def ranges(names):
        return {k: [min(quotes[t][k] for t in names), max(quotes[t][k] for t in names)]
                for k in ("as", "bs")}

    bounds, limited = {}, []
    for name in CORE:
        q = quotes[name]
        n, d = q["ap"].as_integer_ratio()
        assert n > 0 and d > 0
        gross, visible = 3900 * STEP * d, q["as"] * STEP
        cap = min(gross // n, visible)
        assert 0 < cap <= visible and cap * n <= gross
        assert cap + 1 > visible or (cap + 1) * n > gross
        if visible < gross // n:
            limited.append(name)
        else:
            assert cap < visible
        bounds[name] = cap
    assert limited == "ABAT ALMU AMST LGHL ONCY QNME RAVE TULP".split()
    return dict(entry_sha256=DIGEST, raw_integer_sizes=2*len(quotes), all_ranges=ranges(quotes),
                core_ranges=ranges(CORE), core_count=len(bounds), gross_usd=3900,
                size_limited=limited, budget_limited_count=len(bounds)-len(limited),
                cap_microshares=bounds, descriptive_only=True, orders=0)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
