"""Synthetic controls only. No files or market observations are generated."""
from decimal import Decimal
import json
from pathlib import Path
import runpy


def check():
    evaluate = runpy.run_path(str(Path(__file__).with_name("forward.py")))["evaluate"]
    start = 1780000000000
    a = dict(market="SOL-USD", seen_ms=start, source_ms=start, bid="1.99", ask="2",
             bid_size="10", ask_size="1")
    b = dict(a, seen_ms=start + 30000, source_ms=start + 30000)
    n = rejected = 0

    def run(x=a, y=b, **options):
        nonlocal n
        result = evaluate(x, y, **({"capital": 8, "cap": "2.66"} | options))
        n += 1
        assert json.loads(json.dumps(result, allow_nan=False)) == result
        assert result["research_only"] and result["orders"] == 0
        if result["status"] == "open":
            assert result["quantity"] == result["residual"] != "0"
            assert result["exit_proceeds"] is result["pnl"] is None
        if result["status"] == "no_entry":
            assert result["cash"] == result["capital"] and result["quantity"] == "0"
            assert result["entry_cost"] is result["exit_proceeds"] is result["pnl"] is None
        assert Decimal(result["cash"]) == (Decimal(result["capital"]) - Decimal(result["entry_cost"] or 0)
                                          + Decimal(result["exit_proceeds"] or 0))
        return result

    flat = run()
    assert (flat["entry_cost"], flat["exit_proceeds"], flat["pnl"]) == ("2.02", "1.97", "-0.05")
    higher = dict(b, bid="2.1", ask="2.2")
    assert run(y=higher)["pnl"] == "0.06"
    assert run(y=higher, fee_bps=120)["pnl"] == "0.04"
    assert run(y=dict(b, bid_size="1"))["status"] == "closed"
    for y, reason in ((None, "later_missing"), (dict(b, bid_size="0"), "later_nonpositive"),
                      (dict(b, bid_size="0.999"), "exit_depth"), (dict(b, bid="0.99"), "exit_minimum"),
                      (dict(b, bid="2"), "later_crossed_or_locked"),
                      (dict(b, market="BTC-USD"), "market_mismatch"),
                      (dict(b, seen_ms=b["seen_ms"] + 15001), "later_stale"),
                      (dict(b, source_ms=b["seen_ms"] + 1), "later_future"),
                      (dict(b, seen_ms=start + 29999, source_ms=start + 29999), "seen_gap"),
                      (dict(b, source_ms=start + 29999), "source_gap"),
                      (dict(b, seen_ms=start + 3600001, source_ms=start + 3600001), "seen_gap"),
                      (dict(b, seen_ms=start - 30000, source_ms=start - 30000), "seen_gap")):
        hold = run(y=y)
        assert hold["reason"] == reason and hold["status"] == "open"
        assert hold["cash"] == "5.98" and hold["quantity"] == flat["quantity"]
    assert run(y=dict(b, seen_ms=start + 45000))["status"] == "closed"
    assert run(y=dict(b, seen_ms=start + 3600000, source_ms=start + 3600000))["status"] == "closed"
    assert run(dict(a, source_ms=start - 1),
               dict(b, seen_ms=start + 3600000, source_ms=start + 3600000))["reason"] == "source_gap"
    assert run(x=dict(a, source_ms=start - 15000))["status"] == "closed"
    assert run(x=dict(a, source_ms=start - 15001))["reason"] == "earlier_stale"
    for bad in (None, dict(a, extra=True), dict(a, seen_ms=True), dict(a, market="OTHER"),
                dict(a, bid="2.01"), dict(a, ask=2), dict(a, ask="NaN"), dict(a, ask="1e2"),
                dict(a, bid_size="0"), dict(a, ask_size="-1"), dict(a, ask_size="0.0009")):
        assert run(x=bad)["status"] == "no_entry"
    deep = dict(a, ask_size="20000")
    assert run(x=deep)["quantity"] == "1.322"
    assert run(deep, min_notional="10")["reason"] == "entry_minimum"
    assert run(min_notional="2")["reason"] == "exit_minimum"
    assert run(y=dict(b, bid="2", ask="2.1"), min_notional="2")["status"] == "closed"
    assert run(deep, base_step="0.1")["quantity"] == "1.3"
    large = run(deep, dict(b, bid_size="20000"), capital="40000.00", cap="13333.33", min_notional="10")
    assert (large["quantity"], large["entry_cost"], large["exit_proceeds"]) == ("6626.903", "13333.33", "13108.41")
    for asset in ("BTC-USD", "ETH-USD"):
        entry = dict(a, market=asset, ask="100000", bid="99999")
        out = dict(b, market=asset, ask="100000", bid="99999")
        assert run(entry, out)["quantity"] == "0.00002644"
        assert run(entry, out, base_step="0.000001")["quantity"] == "0.000026"
    for options in ({"base_step": "0.0001"}, {"base_step": 1}, {"min_notional": "0.99"},
                    {"min_notional": 10}, {"capital": 9}, {"cap": "2.67"},
                    {"cap": "2.666"}, {"fee_bps": True}, {"max_gap_ms": 1}):
        try:
            run(**options)
        except ValueError:
            rejected += 1
        else:
            raise AssertionError(options)
    return dict(synthetic_cases=n + rejected, outcomes=n, invalid_configuration=rejected,
                observed_inputs=0, research_only=True, orders=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
