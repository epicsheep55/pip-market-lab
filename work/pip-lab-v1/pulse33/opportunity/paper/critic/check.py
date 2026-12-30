"""Independent paper-screen comparison on 30 December 2026, synthetic UTC only."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent


def run():
    inputs = run_path(str(HERE / "evidence.py"))
    gate = inputs["upstream"]()["parse_quotes"]
    assess = run_path(str(HERE.parent / "quotes.py"))["assess"]
    seen, ns, tag = inputs["SEEN"], inputs["NS"], inputs["tag"]
    counts = Counter()
    added = 0

    def compare(symbol, part, receipt):
        oracle, accept = inputs["oracle"](symbol, part, receipt)
        packet = gate({"quotes": {symbol: part}}, receipt)
        upstream, = (r for r in packet["rows"] if r["symbol"] == symbol)
        assert upstream["status"] == oracle
        expected = oracle
        if oracle == "recent IEX":
            lag = receipt - inputs["parse_tag"](part["t"])
            if accept:
                expected = "pass"
            elif lag > 5 * ns:
                expected = "too old for paper"
            else:
                expected = "spread over 25 bps"
        result = assess(symbol, part, tag(receipt))
        assert result["symbol"] == symbol and result["status"] == expected, (symbol, expected, result)
        assert (result["status"] == "pass") is accept
        if "source_utc" in upstream:
            stamp = inputs["parse_tag"](upstream["source_utc"])
            assert inputs["parse_tag"](result["source_utc"]) == stamp
            assert type(result["age_ns"]) is int and result["age_ns"] == receipt - stamp
        if oracle == "recent IEX":
            b, a = Fraction(upstream["bid"]), Fraction(upstream["ask"])
            assert Fraction(result["spread_bps_exact"]) == (a - b) / ((a + b) / 2) * 10000
            assert (result["bid_units"], result["ask_units"]) == (part["bs"], part["as"])
        counts[expected] += 1

    for case in inputs["cases"]():
        compare(*case)
    initial = counts.total()
    # Cross the age and spread limits with condition faults and a blocked reference.
    for symbol, age, ask, condition in product(
        ("AAPL", "SPY"), (-1, 0, 5*ns-1, 5*ns, 5*ns+1, 90*ns, 90*ns+1),
        (799, Decimal("800.9999999999"), 801, Decimal("801.0000000001"), 802.0),
        (["R"], ["R", "T"]),
    ):
        part = inputs["fixture"](symbol) | {"t": tag(seen - age), "ap": ask, "c": condition}
        compare(symbol, part, seen)
        added += 1
    bad = 0
    for sym, t in (("AAPL ", tag(seen)), ("aapl", tag(seen)), ("VNQI", tag(seen)),
                   ("AAPL", tag(seen)[:-1]), ("AAPL", tag(seen)[:-1] + "0Z"),
                   ("AAPL", tag(seen)[:-1] + "-05:00"), ("AAPL", None), ("AAPL", seen)):
        try:
            assess(sym, inputs["fixture"](), t)
        except ValueError:
            bad += 1
    assert bad == 8 and added == 140 and initial == 194
    return {"common_rows": initial, "crossed_cases": added, "status": dict(counts),
            "malformed_rejected": bad, "orders": 0, "research_only": True}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
