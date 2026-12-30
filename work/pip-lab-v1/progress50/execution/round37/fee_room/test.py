"""Independent exact arithmetic checks on synthetic dual-field cases."""
from decimal import Decimal, localcontext
from collections import Counter
from fractions import Fraction
from pathlib import Path
from runpy import run_path
import json

assert __debug__
here = Path(__file__).resolve().parent
corpus = run_path(str(here / "cases.py"))
guard = run_path(str(here.parents[1] / "round35/fee_room/rule.py"))["check"]
vectors = list(corpus["_vectors"]())
assert len({name for name, _, _ in vectors}) == len(vectors)
assert len({(p, f) for _, p, f in vectors}) == len(vectors)
agree = passed = primary = rounded = 0
with localcontext(prec=3):
    for name, p, f in vectors:
        d = json.loads('{"priceImpact":' + p + ',"priceImpactPct":"' + f + '"}', parse_float=Decimal)
        first, second = Fraction(p), Fraction(f) * 100
        ok = first == second and abs(first) <= 1
        agree += first == second
        passed += ok
        primary += abs(first) <= 1
        rounded += not ok and float(first) == float(second) and abs(float(first)) <= 1
        for leg in ("buy", "sale"):
            expected = tuple(leg + "_impact_" + code for code, fail in (
                ("current_limit", abs(first) > 1), ("legacy_limit", abs(second) > 1),
                ("conflict", first != second)) if fail)
            assert guard(d, leg) == expected, name
print("Round35 exact-equality baseline", len(vectors), "pairs,", agree, "equal,", passed, "strict passes,", primary,
      "primary passes,", rounded, "false passes if both converted to float after scaling")

rows = list(corpus["cases"]())
assert rows == list(corpus["cases"]())
assert len(rows) == len({row["id"] for row in rows}) == len(vectors) * 2
counts = Counter()
rounding = Counter()
for row in rows:
    leg = row["id"].split("_")[0]
    quote = row[leg]
    assert leg in ("buy", "sale")
    assert row["buy"]["otherAmountThreshold"] == row["sale"]["inAmount"]
    assert type(quote["priceImpact"]) in (Decimal, int)
    assert type(quote["priceImpactPct"]) is str and 1 <= len(quote["priceImpactPct"]) <= 40
    p, f = Fraction(quote["priceImpact"]), Fraction(quote["priceImpactPct"]) * 100
    if abs(p) > 1:
        kind = "original_hold"
    elif p * f < 0:
        kind = "ambiguous"
    elif abs(f) > 1 or abs(p - f) > Fraction(1, 1000000):
        kind = "contradiction"
    else:
        kind = "consistent"
    assert row["kind"] == kind and row["expect"] == ("keep" if kind == "consistent" else "hold"), row["id"]
    counts[kind] += 1
    a, b = float(p), float(f)
    binary_ok = (max(abs(a), abs(b)) <= 1 and abs(a - b) <= .000001 and
                 not (a < 0 < b or b < 0 < a))
    if binary_ok != (kind == "consistent"):
        rounding["false_keep" if binary_ok else "false_hold"] += 1
# 27 designs x 2 signs x 2 legs. Six designs disagree by magnitude or cap side.
assert counts == {"original_hold": 12, "ambiguous": 16, "contradiction": 24, "consistent": 56}
print(len(rows), "leg checks", counts)
print("Float after exact scaling, then toleranced comparison", rounding)
