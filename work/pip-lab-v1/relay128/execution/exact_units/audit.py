"""Synthetic quote and receipt comparisons. All mutations leave the body pair intact."""
from copy import deepcopy
import json


def _minimum(expected):
    return (expected * 9926 + 9999) // 10_000


def _paired(packet):
    trace = packet["trace"]
    c = trace["candidates"][0]
    assert (c["buy"], c["sale"]) == (0, 1)
    a, b = trace["events"][:2]
    buy, sale = (json.loads(event["body"]) for event in (a, b))
    for event, q in ((a, buy), (b, sale)):
        assert event["slip_bps"] == q["slippageBps"] == 74
        assert str(event["raw"]) == q["inAmount"] == q["routePlan"][0]["swapInfo"]["inAmount"]
        assert q["outAmount"] == q["routePlan"][-1]["swapInfo"]["outAmount"]
        assert str(_minimum(int(q["outAmount"]))) == q["otherAmountThreshold"]
    assert buy["inAmount"] == "500000"
    assert buy["otherAmountThreshold"] == sale["inAmount"] == str(c["tokens"])
    assert sale["otherAmountThreshold"] == str(c["back"])


def check(fixture, inspect):
    counts = dict(controls=0, wrong_minimum=0, expected_as_minimum=0,
                  stale_pair=0, binary64_collision=0, rounded_pair=0)

    def probe(n, group, buy=None, sale=None):
        p = deepcopy(fixture(n))
        _paired(p)
        p["receipt"]["buy"].update(buy or {})
        p["receipt"]["sale"].update(sale or {})
        before = deepcopy(p)
        result = inspect(p)
        assert before == p
        matched = group == "controls"
        assert result["matched"] is matched and bool(result["reasons"]) is not matched, (n, group)
        assert all(result[k] is False for k in ("trusted", "live_authority", "admissible"))
        assert all(result[k] == 0 for k in ("verified_trades", "official_credit", "calls", "delay_ms"))
        counts[group] += 1

    for n in (1, 2, 3):
        probe(n, "controls")
    for delta in (-1, 1):
        probe(1, "wrong_minimum", buy=dict(minimum_raw=str(992600 + delta)))
        probe(1, "wrong_minimum", sale=dict(minimum_raw=str(486374 + delta)))
    probe(1, "expected_as_minimum", buy=dict(minimum_raw="1000000"), sale=dict(input_raw="1000000"))
    probe(1, "expected_as_minimum", sale=dict(minimum_raw="490000"))

    # Both accounts obey integer rounding and chain their own buy minimum to their sale.
    # The second account describes a different expected output and lot.
    for n in (1, 3):
        original = fixture(n)["receipt"]["buy"]
        for delta in (-1, 1):
            actual = int(original["minimum_raw"])
            expected = (actual + delta) * 10_000 // 9926
            minimum = _minimum(expected)
            assert minimum == actual + delta
            if n == 3:
                assert actual == 2**53 + 4 and float(actual) == float(minimum)
                # All differing receipt quantities collapse to the same binary64 value.
                probe(n, "binary64_collision", buy=dict(minimum_raw=str(minimum)),
                      sale=dict(input_raw=str(minimum)))
            probe(n, "rounded_pair" if n == 3 else "stale_pair",
                  buy=dict(output_raw=str(expected), minimum_raw=str(minimum)),
                  sale=dict(input_raw=str(minimum)))
    return dict(tests=sum(counts.values()), held=sum(counts.values()) - counts["controls"], **counts)
