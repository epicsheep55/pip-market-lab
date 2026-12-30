"""PIP-402. External comparison to a pinned fictional PIP-392 example only."""
from collections import Counter
from copy import deepcopy

# Verified against evidence/round47/Template.json SHA-256
# f918d1174d17e9b196ae9fc66814538fc86e81283091c9e84c8204a25c2561bc
# Amounts compare as stored integers. No repricing or recomputation of minimums.
CONTRACT = {
    "signal": dict(quote="USDC", quote_decimals=6, principal=500000, lot=993),
    "market": dict(quote="USDC", quote_decimals=6, principal=500000, lot=993),
    "buy": dict(quote="USDC", requested_bps=74, input_raw=500000, output_raw=1000, minimum_raw=993),
    "sale": dict(quote="USDC", requested_bps=74, input_raw=993, output_raw=490000, minimum_raw=486374),
}


def check(fixture, compare):
    counts = Counter()
    sample = fixture()
    for leg, fields in CONTRACT.items():
        for key, value in fields.items():
            assert type(sample[leg][key]) is type(value) and sample[leg][key] == value

    def probe(p, group, expected=False):
        before = deepcopy(p)
        out = compare(p)
        assert p == before and out["fictional_match"] is expected, group
        assert type(out["reasons"]) is list and bool(out["reasons"]) is (not expected)
        assert out["trusted"] is out["live_authority"] is False
        for key in ("verified_trades", "official_credit"):
            assert type(out[key]) is int and out[key] == 0
        counts[group] += 1

    probe(deepcopy(sample), "baseline", True)
    for leg, fields in CONTRACT.items():
        for key, value in fields.items():
            p = deepcopy(sample)
            del p[leg][key]
            probe(p, "missing")
            if type(value) is str:
                variants = ("USDT", "usdc", "USDC ", "", None)
            else:
                variants = (value - 1, value + 1, float(value), str(value), 0, -1,
                            True, False, None, 2**64 - 1, 2**64)
            for variant in variants:
                p = deepcopy(sample)
                p[leg][key] = variant
                probe(p, "changed_" + key)

    for principal in (499999, 500001, 500, 500000000, 500000.0):
        p = deepcopy(sample)
        p["signal"]["principal"] = p["market"]["principal"] = p["buy"]["input_raw"] = principal
        probe(p, "rewritten_principal")
    for lot in (992, 994, 1000, 993000, 2**53+1, 993.0):
        p = deepcopy(sample)
        p["signal"]["lot"] = p["market"]["lot"] = p["buy"]["minimum_raw"] = p["sale"]["input_raw"] = lot
        probe(p, "rewritten_lot")
    for scale in (3, 9):
        p = deepcopy(sample)
        p["signal"]["quote_decimals"] = p["market"]["quote_decimals"] = scale
        p["signal"]["principal"] = p["market"]["principal"] = p["buy"]["input_raw"] = 5*10**(scale-1)
        probe(p, "rewritten_scale")
    p = deepcopy(sample)
    for leg in CONTRACT:
        p[leg]["quote"] = "USDT"
    probe(p, "rewritten_currency")
    for bps in (0, 73, 75, 76):
        p = deepcopy(sample)
        p["buy"]["requested_bps"] = p["sale"]["requested_bps"] = bps
        probe(p, "rewritten_request")
    # PIP-394 has the same entry and return, yet a different gross and minimum token lot.
    p = deepcopy(sample)
    p["buy"]["output_raw"] = 1000000
    p["signal"]["lot"] = p["market"]["lot"] = p["buy"]["minimum_raw"] = p["sale"]["input_raw"] = 992600
    assert p["sale"]["minimum_raw"] == 486374 and p["buy"]["input_raw"] == 500000
    probe(p, "other_lot_same_return")
    return dict(checks=sum(counts.values()), refusals=sum(counts.values())-1, groups=dict(counts),
                original_lot=993, different_lot=992600, shared_return_micro_usdc=486374)
