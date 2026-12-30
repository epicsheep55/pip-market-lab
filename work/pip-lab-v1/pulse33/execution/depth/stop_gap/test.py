"""Synthetic quantity, cap and cash controls only. Do not read a market book."""
from fractions import Fraction as F
from pathlib import Path
import json
import runpy


def check():
    sweep = runpy.run_path(str(Path(__file__).with_name("exit.py")))["sweep"]
    counts = dict(closed=0, partial=0, open=0, invalid=0)
    base = dict(quantity="3", step="0.001", fee_bps=60)

    def sample(bids, **overrides):
        config = base | overrides
        before = json.dumps(bids)
        r = sweep(bids, **config)
        assert json.loads(json.dumps(r, allow_nan=False)) == r and before == json.dumps(bids)
        sold, left, qty = (F(r[k]) for k in ("sold", "residual", "quantity"))
        assert sold + left == qty == F(config["quantity"])
        assert sold % F(config["step"]) == 0
        if sold:
            assert r["status"] == ("partial" if left else "closed")
            assert r["levels_used"] and r["cap_ok"] is True
            assert F(r["gross"]) >= F(config.get("minimum", "10"))
            assert F(r["weighted_impact_bps"]) <= 100
            assert 100 * F(r["worst_bid"]) >= 99 * F(bids[0][0])
            assert F(r["fee"]) == F(r["gross"]) * config["fee_bps"] / 10000
            assert 0 <= F(r["gross"]) - F(r["fee"]) - F(r["proceeds"]) < F(".01")
        else:
            assert r["status"] == "open" and r["levels_used"] == 0 and not r["cap_ok"]
            assert all(r[k] is None for k in ("gross", "fee", "proceeds", "worst_bid", "weighted_impact_bps"))
        counts[r["status"]] += 1
        return r

    levels = [["100", "1"], ["99", "2"]]
    full = sample(levels)
    assert (full["levels_used"], full["gross"], full["fee"], full["proceeds"],
            full["weighted_impact_bps"]) == (2, "298", "1.788", "296.21", "66.666667")
    assert sample(levels, fee_bps=120)["proceeds"] == "294.42"
    top = sample(levels, top_only=True)
    assert top["proceeds"] == "99.40" and top["residual"] == "2" and top["levels_used"] == 1
    # Accept exactly 100 bps without changing the reference when level one is dust.
    dust = [["100", "0.0009"], ["99", "1"]]
    assert sample(dust, quantity="1")["weighted_impact_bps"] == "100.000000"
    assert sample(dust, top_only=True)["reason"] == "no_whole_units"
    assert sample([dust[0], ["98.999999", "1"]])["reason"] == "impact_limit"
    # Including the bad level would leave the average well inside the ceiling.
    excluded = sample([["100", "10"], ["98.99", "0.1"]], quantity="10.1")
    assert excluded["reason"] == "impact_limit" and excluded["sold"] == "10"
    assert excluded["residual"] == "0.1" and excluded["weighted_impact_bps"] == "0.000000"
    # Sub-increment leftovers at distinct levels cannot be pooled.
    zz = sample([["10000", "0.0019"], ["9999", "0.0019"]], quantity="0.003")
    assert zz["sold"] == "0.002" and zz["residual"] == "0.001" and zz["proceeds"] == "19.87"
    assert sample([["10000", "0.0009"], ["9999", "0.0009"]])["reason"] == "no_whole_units"
    assert sample([["100", "5"]], quantity="0.10099")["residual"] == "0.00099"
    # Only the joint gross can clear the minimum. Zero credit on a failed minimum.
    joint = [["1001", "0.0059"], ["1000", "0.0059"]]
    assert sample(joint, quantity="0.01")["proceeds"] == "9.94"
    assert sample(joint, top_only=True)["reason"] == "minimum"
    assert sample([["1000", ".0059"], ["999", ".0059"]])["reason"] == "minimum"
    assert sample([["100", ".1"]])["proceeds"] == "9.94"
    assert sample([["100", ".1"]], minimum="10.01")["reason"] == "minimum"
    # Different hypothetical published minimum, with the old default retained.
    five = [["100", ".05"]]
    assert sample(five, quantity="0.05")["reason"] == "minimum"
    assert sample(five, quantity="0.05", minimum="5.00")["proceeds"] == "4.97"
    assert sample(five, quantity="0.05", minimum="5.01")["reason"] == "minimum"
    assert sample([["100", ".01"]], quantity=".01", minimum="1")["proceeds"] == "0.99"
    # Applying cent rounding separately at each level would return 19.95 instead.
    assert sample([["100.5", "0.1"], ["100.4", "0.1"]], quantity="0.2")["proceeds"] == "19.96"
    assert sample([["50000", ".000200009"]], step=".00000001")["sold"] == "0.0002"
    assert sample([["2000", ".0050009"]], step=".000001")["sold"] == "0.005"
    assert sample([], quantity="1")["reason"] == "no_bids"
    assert sample(levels, quantity="0")["reason"] == "zero_quantity"
    assert sample(levels, quantity=".0001")["reason"] == "no_whole_units"

    bad_books = [None, {}, [["100", "1"], ["101", "2"]], [["100", "1"], ["100", "2"]],
                 [["NaN", "2"]], [["1e3", "3"]], [["1", "0"]], [["0", "1"]],
                 [["100", "1", "2"]], [[100, "1"]], [["100", True]], [["100", "-2"]]]
    bad_opts = [dict(step="0"), dict(step=True), dict(quantity=-1), dict(quantity="-1"),
                dict(fee_bps=True), dict(fee_bps=60.0), dict(minimum="0.99"), dict(top_only=1)]
    for bad, opts in ([(b, {}) for b in bad_books] + [(levels, opt) for opt in bad_opts]):
        try:
            sweep(bad, **(base | opts))
        except ValueError:
            counts["invalid"] += 1
        else:
            raise AssertionError("invalid input accepted")
    return dict(synthetic_cases=sum(counts.values()), counts=counts, observed_inputs=0,
                research_only=True, orders=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
