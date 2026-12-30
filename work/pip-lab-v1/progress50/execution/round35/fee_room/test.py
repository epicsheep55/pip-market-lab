"""Synthetic /order inputs. No installed modules are imported."""
from decimal import Decimal, localcontext
from pathlib import Path
from runpy import run_path
import json

assert __debug__
here = Path(__file__).resolve().parent
old = run_path(str(here.parents[1] / "round29/fee_room/test.py"))
check = run_path(str(here / "rule.py"))["check"]
parser = old["harness"]
src = old["entry"]
assert src.index("impact = _impact(data)") < src.index("_route(c, data, src, dst, raw, out)")
assert "impact_pct=max(impact, reverse_impact)" in src


def stage(d):
    try:
        value = parser["impact"](d)
    except parser["Unavailable"]:
        return "parser"
    return "over" if value > 1 else "within"


def both(d, *reasons):
    for side in ("buy", "sale"):
        actual = check(d, side)
        assert actual == tuple(side + "_impact_" + reason for reason in reasons), (d, actual)


prior = lost = 0
for body, ok, loses in old["cases"]():
    exact = json.loads(body, parse_float=Decimal)
    binary = json.loads(body)
    assert (stage(exact) == "within") is ok
    assert (stage(binary) == "within") is (ok or loses)
    # The sole primary pass with two fields in the older fixtures reports 0% vs 3%.
    expected = ok and exact != {"priceImpact": 0, "priceImpactPct": "0.03"}
    for side in ("buy", "sale"):
        assert (check(exact, side) == ()) is expected
    if type(binary.get("priceImpact")) is float:
        both(binary, "precision")
    if loses:
        assert stage(exact) == "parser" and stage(binary) == "within"
        both(exact, "current_limit")
    lost += loses
    prior += 1
assert prior == 30 and lost == 8


def dual():
    for sign in ("", "-"):
        other = "-" if not sign else ""
        v = Decimal(sign + "0.4")
        yield v, sign + "4.00E-3", "within", ()
        yield v, other + "0.004", "within", ("conflict",)
        yield v, sign + "0.003", "within", ("conflict",)
        yield v, sign + "0.010000000000000001", "within", ("legacy_limit", "conflict")
        yield v, None, "within", ("legacy_invalid",)
        yield v, "bad", "within", ("legacy_invalid",)
        yield Decimal(sign + "1"), sign + "0.010", "within", ()
        yield Decimal(sign + "1.0000000000000001"), sign + "0.01", "parser", ("current_limit", "conflict")
        yield Decimal(sign + "1.1"), sign + "0.011", "over", ("current_limit", "legacy_limit")
        yield Decimal(sign + "1.1"), sign + "0.001", "over", ("current_limit", "conflict")
    yield 0, "-0.0", "within", ()
    for bad in (None, True, "0.1", Decimal("NaN"), Decimal("Infinity")):
        yield bad, "0.001", "parser", ("current_invalid",)


total = held = 0
with localcontext(prec=3):
    for v, s, outcome, reasons in dual():
        d = dict(priceImpact=v, priceImpactPct=s)
        assert stage(d) == outcome
        both(d, *reasons)
        held += bool(reasons) and outcome == "within"
        total += 1
both({}, "missing")
both(None, "shape")
assert check({}, "unknown") == ("invalid_side",)
assert (total, held) == (26, 10)
print(prior, "reused inputs,", lost, "float-first false passes")
print(total, "dual-field inputs,", held, "additional holds among within-limit primary values")
