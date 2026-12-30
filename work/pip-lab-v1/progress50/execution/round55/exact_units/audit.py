"""Future-v1 exact quantity controls. No files, services, or real observations."""
from collections import Counter
from copy import deepcopy

MAX = 2**64 - 1


def check(fixture, classify):
    original = fixture()
    counts = Counter()
    expected = {"buy": ("500000", "1000", "993"), "sale": ("993", "490000", "486374")}
    keys = ("input_raw", "output_raw", "minimum_raw")
    assert type(original["principal"]) is int and original["principal"] == 500000
    assert original["veto"] is True and original["macro"] is False
    for side, values in expected.items():
        assert tuple(original[side][field] for field in keys) == values

    def probe(row, group, ok=False):
        snapshot = deepcopy(row)
        out = classify(row)
        assert row == snapshot
        assert out["admissible"] is ok, group
        assert type(out["reasons"]) is list and bool(out["reasons"]) is (not ok)
        assert (out["state"] == "admissible") is ok
        assert out["live_authority"] is False
        for key in ("verified_trades", "official_credit"):
            assert type(out[key]) is int and out[key] == 0
        counts[group] += 1

    probe(deepcopy(original), "admissible_despite_veto", True)
    for side in ("buy", "sale"):
        for field in keys:
            text = original[side][field]
            n = int(text)
            broken = (None, False, True, n, float(n), [], {}, "", "0", "00", "0"+text,
                      "-"+text, "+"+text, " "+text, text+" ", text+"\n", text+".0",
                      text+"e0", text+"_0", chr(0xFF10+int(text[0]))+text[1:],
                      str(2**64), "9"*4301)
            for value in broken:
                row = deepcopy(original)
                row[side][field] = value
                probe(row, "bad_raw_" + side)
            row = deepcopy(original)
            del row[side][field]
            probe(row, "missing_raw")
        row = deepcopy(original)
        row[side]["output_raw"] = str(int(row[side]["minimum_raw"]) - 1)
        probe(row, "minimum_above_output")
        for bps in (True, 74.0, "74", 73, 75, None):
            row = deepcopy(original)
            row[side]["requested_bps"] = bps
            probe(row, "wrong_request_profile")

    for value in (500000.0, "500000", True, False, 0, 499999, 500001, 750000, None):
        row = deepcopy(original)
        row["principal"] = value
        probe(row, "wrong_principal")
    for value in (499999, 500001, 750000, 500, 500000000):
        row = deepcopy(original)
        row["buy"]["input_raw"] = str(value)
        probe(row, "wrong_buy")
        row["principal"] = value
        probe(row, "wholly_resized")
    for amount in ("1", "992", "994", "1000", "992600", "993000"):
        row = deepcopy(original)
        row["sale"]["input_raw"] = amount
        probe(row, "wrong_sale_lot")
    for value in ("0", "1.0", 1, True, "01", str(MAX+1), "9"*4301):
        row = deepcopy(original)
        row["buy"]["output_raw"] = row["buy"]["minimum_raw"] = row["sale"]["input_raw"] = value
        probe(row, "matching_but_invalid_lot")
    # At large magnitudes adjacent lots can look equal if converted to binary64.
    for high in (2**53+1, MAX):
        low = (high * 9926 + 9999) // 10000
        row = deepcopy(original)
        row["buy"].update(output_raw=str(high), minimum_raw=str(low))
        row["sale"]["input_raw"] = str(low - 1)
        probe(row, "large_lot_off_by_one")
        row = deepcopy(original)
        row["sale"].update(output_raw=str(high-1), minimum_raw=str(high))
        probe(row, "large_inverted_return")
    assert fixture() == original
    return dict(checks=sum(counts.values()), malformed_or_mismatched=sum(counts.values())-1,
                groups=dict(counts), exact_principal=500000, minimum_lot="993",
                minimum_return="486374", official_credit=0, verified_trades=0, live_authority=False)
