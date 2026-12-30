"""Checks only the projection boundary, using the three observed cases."""
from decimal import Decimal
from pathlib import Path
import json
import runpy


def test():
    result = runpy.run_path(str(Path(__file__).with_name("projection.py")))["cases"]()
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    rows = result["assigned"]
    assert result["selected"] - len(rows) == result["other_slots"] == sum(result["early_holds"].values())
    assert [(c["position"], c["slot"], c["coin"], c["pool"]) for c in rows] == [
        (1, 1, 1, 1), (4, 2, 7, 7), (8, 3, 11, 11)]
    assert [c["chart_ready"] for c in rows] == [False, True, True]
    assert [c["entry"]["minimum_raw"] for c in rows] == [614086023, 274183865, 616126773]
    assert [c["reason"] for c in rows] == ["exit_response", "entry_impact", "entry_wrong_pool"]
    assert [Decimal(c["entry"]["impact_pct"]) > 1 for c in rows] == [False, True, False]
    assert rows[0]["sale"]["input_raw"] == rows[0]["entry"]["minimum_raw"]
    assert rows[0]["sale"]["input_raw"] != rows[0]["entry"]["nominal_raw"]
    assert rows[0]["sale"]["minimum_raw"] == 569188 and Decimal(rows[0]["sale"]["impact_pct"]) > 1
    for x in rows:
        assert x["sale_exists"] == (x["sale"] is not None) == x["entry_validated"]
        assert x["entry_ok"] == (None if not x["sale_exists"] else [x["entry_ok_us"]*1000, x["entry_ok_ns"]])
        assert not any(x[k] is not None for k in ("source_age_ns", "earlier_baseline", "quote_label", "price_unit"))
        assert x["features"]["whale_wallets"] is None and not x["flags"]["creator_history"]
        assert {k for k, v in x["votes"].items() if v} == {"MIGRATION", "RUG_GUARD"}
        assert x["yes"] == 2 and not x["fresh_all"]
        assert all(x[k][0] % 1000 == 0 for k in ("screen", "begin", "finish", "review"))
    return True


if __name__ == "__main__":
    assert test()
    print("PASS historical projection")
