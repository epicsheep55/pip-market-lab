"""Synthetic checks of the pure quote helper only. Never load packets or collectors."""
from collections import Counter
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path
import json
import runpy


def check():
    quote = runpy.run_path(str(Path(__file__).resolve().parents[1] / "quality.py"))["quote"]
    rows = Counter()
    prefix = "2026-12-30T17:40:"
    seed = {"t": prefix + "08Z", "z": "C", "c": ["R"], "bp": D("998.75"),
            "ap": D("1001.25"), "bs": 1, "as": 10**9, "bx": "V", "ax": "V"}
    prior = dict(seed, t=prefix + "03Z", bp=999, ap=1000)

    def expect(feed, data, why):
        result = quote("AAPL", feed, data)
        rows[why] += 1
        assert result["why"] == why, (feed, why, result)
        assert result["state"] == (why if why in ("tight", "wide") else "invalid")
        assert (result["spread"] is not None) == (why in ("tight", "wide"))
        return result

    for f in ("iex", "sip"):
        exact = expect(f, [seed, prior], "tight")
        assert exact["spread"] == F(25) and exact["age_ns"] == 0
        high = expect(f, [dict(seed, ap=D("1001.2500000001")), prior], "wide")
        low = expect(f, [dict(seed, ap=D("1001.2499999999")), prior], "tight")
        assert low["spread"] < 25 < high["spread"]
        assert round(low["spread"], 8) == round(high["spread"], 8) == 25
        assert expect(f, [prior], "tight")["age_ns"] == 5_000_000_000
        one = dict(seed, t=prefix + "07.999999999Z")
        assert expect(f, [one, dict(seed, t=prefix + "07.999999998Z")], "tight")["age_ns"] == 1
        expect(f, [seed, dict(seed, t=prefix + "08.000000000+00:00")], "tie")
        expect(f, [one, seed], "reversal")
        for clock in ("02.999999999Z", "08.000000001Z"):
            expect(f, [dict(seed, t=prefix + clock)], "outside")
        expect(f, [dict(seed, t=prefix + "07.9999999991Z")], "time")
        expect(f, [dict(seed, bp=998.75, ap=1001.25)], "tight")
        expect(f, [dict(seed, bp=799, ap=801)], "tight")
        expect(f, [dict(seed, bp=1002), prior], "locked_or_crossed")
        expect(f, [dict(seed, c=["R", "R"])], "condition")
        expect(f, [dict(seed, z="V")], "tape")
        expect(f, [dict(seed, symbol="MSFT")], "identity")
        for field, reason in (("bp", "price"), ("ap", "price"), ("bx", "venue"),
                              ("ax", "venue"), ("bs", "size"), ("as", "size")):
            expect(f, [{k: v for k, v in seed.items() if k != field}, prior], reason)
            expect(f, [seed | {field: None}, prior], reason)
        for value in (True, "998.75", D("NaN"), 0, float("inf"), D("998.75000000001")):
            expect(f, [dict(seed, bp=value), prior], "price")
        for value in (True, 1.0, D(1), 0, 10**9 + 1, "1"):
            expect(f, [dict(seed, bs=value), prior], "size")
        expect(f, [dict(seed, bx="Q", ax="N")], "tight" if f == "sip" else "venue")
        expect(f, [dict(seed, bx="V", ax="Q")], "tight" if f == "sip" else "venue")
        expect(f, [dict(seed, bx="Q", venue="IEX")], "venue")
        expect(f, [dict(seed, bx="v")], "venue")
        expect(f, [seed, {"t": prior["t"]}], "tight")
        # Only the packet wrapper can categorize a genuine empty reply as missing.
        expect(f, [], "row_shape")
    return dict(research_only=True, orders=0, observed_rows=0, synthetic_cases=sum(rows.values()),
                reasons=dict(rows), exact_boundary="tight", rounded_equal_but_above="wide",
                earlier_substitutions=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
