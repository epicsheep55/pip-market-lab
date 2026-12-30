"""PIP-437. Exhaustive two-origin joins for a fixed market and fixed quantities."""
from copy import deepcopy
from itertools import product


def check(fixture, inspect):
    controls = [fixture(1), fixture(2)]
    first, second = controls
    assert first["trace"]["candidates"] == second["trace"]["candidates"]
    assert first["trace"]["batch"] != second["trace"]["batch"]
    for key in ("asset", "pool", "network", "venue", "quote", "principal"):
        assert first["review"][key] == second["review"][key]
    for key in ("observation", "cycle"):
        assert first["review"][key] != second["review"][key]
    for i, side in enumerate(("buy", "sale")):
        a, b = [p["trace"]["events"][i] for p in controls]
        assert a["body"] == b["body"]
        assert b["start_ms"] - a["start_ms"] == b["end_ms"] - a["end_ms"] == 10
        l, r = [p["receipt"][side] for p in controls]
        for k in ("input_raw", "output_raw", "minimum_raw", "attempt"):
            assert l[k] == r[k]
        assert l["requested_ms"] != r["requested_ms"]

    def test(packet, expected, case):
        original = deepcopy(packet)
        out = inspect(packet)
        assert packet == original, case
        assert out["matched"] is expected, case
        assert isinstance(out["reasons"], list) and bool(out["reasons"]) != expected, case
        for key in ("trusted", "live_authority", "admissible"):
            assert out[key] is False, case
        for key in ("official_credit", "verified_trades", "calls", "delay_ms"):
            assert type(out[key]) is int and out[key] == 0, case

    # Partition every changing value once. Batch includes the untouched queue
    # tail, receipt header excludes both legs. Counts are unique source masks.
    mixed = valid = 0
    for mask in product(range(2), repeat=7):
        base, buy, sale, review, header, buy_leg, sale_leg = (controls[i] for i in mask)
        packet = deepcopy(dict(trace=base["trace"], review=review["review"],
                               receipt=header["receipt"]))
        packet["trace"]["events"][:2] = deepcopy([buy["trace"]["events"][0],
                                                  sale["trace"]["events"][1]])
        packet["receipt"]["buy"] = deepcopy(buy_leg["receipt"]["buy"])
        packet["receipt"]["sale"] = deepcopy(sale_leg["receipt"]["sale"])
        same = len(set(mask)) == 1
        assert (packet in controls) == same
        test(packet, same, mask)
        valid += int(same)
        mixed += int(not same)
    assert (valid, mixed) == (2, 126)

    context = attempts = copies = 0
    for i, donor in enumerate(reversed(controls)):
        for field in ("observation", "cycle", "batch"):
            packet = fixture(i + 1)
            # Both summaries agree on the substituted identity in this test.
            for section in (("trace",) if field == "batch" else ("review", "receipt")):
                packet[section][field] = donor[section][field]
            test(packet, False, (i, field))
            context += 1
        for side in ("buy", "sale"):
            packet = fixture(i + 1)
            alternate = packet["trace"]["candidates"][1][side]
            packet["receipt"][side]["attempt"] = alternate
            test(packet, False, (i, side, "receipt"))
            packet["trace"]["candidates"][0][side] = alternate
            test(packet, False, (i, side, "both"))
            attempts += 2
        # Identical bytes are indistinguishable. Agreement after a copy provides
        # no provenance, including after interleaving all preceding refusals.
        packet = fixture(i + 1)
        packet["trace"]["events"][1]["body"] = donor["trace"]["events"][1]["body"]
        assert packet == controls[i]
        test(packet, True, (i, "identical"))
        test(deepcopy(donor), True, (i, "whole"))
        copies += 2
    return dict(controls=valid, mixed_held=mixed, context_held=context,
                attempt_held=attempts, indistinguishable_copies=copies,
                verified_trades=0, official_credit=0)
