"""Run with Python 3.12 -B -I -S test.py. Synthetic values only."""
from decimal import Decimal as D, localcontext
from pathlib import Path
from runpy import run_path
import json

measure = run_path(str(Path(__file__).with_name("rule.py")))["measure"]
checks = 0


def probe(data, kind, signed=None):
    global checks
    out = measure(data)
    src = None
    if isinstance(data, dict):
        src = next((k for k in ("priceImpact", "priceImpactPct") if k in data), None)
    assert out == dict(source=src, signed_pct=signed, kind=kind), (kind, out)
    if signed is not None:
        assert type(out["signed_pct"]) is D and out["signed_pct"].is_signed() == signed.is_signed()
    checks += 1


invalid_points = (None, False, True, [], {}, "-0.1", -0.1, 1.0, float("nan"), float("inf"),
                  float("-inf"), D("-NaN"), D("sNaN"), D("Infinity"),
                  D("100.00000000000000001"), -101, 101, 10**5000)
invalid_ratios = (None, False, True, 0.001, D("-0.01"), "", "+0.01", ".001", "0.",
                  " 0.01", "0.01\n", "0_1", "−0.01", "1.2.3", "１", "NaN",
                  "Infinity", "-1.00001", "1e+999", "1e-0001", "1E", "1e-",
                  "--0.01", "1e++1", "0" * 41, "1e0e0", "0.1%")

for bad in invalid_points:
    probe({"priceImpact": bad}, "invalid")
    probe({"priceImpact": bad, "priceImpactPct": "0.001"}, "invalid")
for bad in invalid_ratios:
    probe({"priceImpactPct": bad}, "invalid")
for bad in (None, [], 0, "priceImpact"):
    probe(bad, "invalid")
probe({}, "missing")
probe({"unrelated": None}, "missing")
probe({"priceImpact": -1}, "boundary", D("-1"))
probe({"priceImpact": 0}, "below", D("0"))
probe({"priceImpact": 100}, "above", D("100"))
probe({"priceImpact": D("-0")}, "below", D("-0"))
probe({"priceImpactPct": "-0.0000"}, "below", D("-0"))
probe({"priceImpactPct": "0"*40}, "below", D("0"))
probe({"priceImpactPct": "-0001e-999"}, "below", D("-1e-997"))
probe({"priceImpactPct": "001E+000"}, "above", D("100"))
probe({"priceImpactPct": "-0.1"}, "above", D("-10"))
probe(json.loads('{"priceImpact":-0.1,"priceImpactPct":"-0.1"}', parse_float=D), "below", D("-0.1"))
probe(json.loads('{"priceImpact":1.0000000000000000001}', parse_float=D), "above", D("1.0000000000000000001"))

# Expected signs, scaling and limit classification come from integer counts.
for n in (-1000000, -10001, -10000, -9999, -1000, -1, 0, 1, 1000, 9999, 10000, 10001, 1000000):
    v = D(str(n) + "e-4")
    state = "above" if abs(n) > 10000 else "boundary" if abs(n) == 10000 else "below"
    probe({"priceImpact": v}, state, v)
    probe({"priceImpactPct": str(n) + "E-006"}, state, v)
    probe({"priceImpact": v, "priceImpactPct": "bogus"}, state, v)
    probe({"priceImpact": v, "priceImpactPct": "0.01"}, state, v)

# Inexact decimal contexts must not move a value across the 1% threshold.
with localcontext() as ctx:
    ctx.prec = 2
    for sign in ("", "-"):
        for state, pct, ratio in (
            ("below", "0." + "9"*34, "0.00" + "9"*34),
            ("above", "1." + "0"*33 + "1", "0.01" + "0"*33 + "1"),
            ("boundary", "1", "0.01"),
        ):
            probe({"priceImpact": D(sign + pct)}, state, D(sign + pct))
            probe({"priceImpactPct": sign + ratio}, state, D(sign + pct))

print(checks, "synthetic impact checks passed")
