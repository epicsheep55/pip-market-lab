"""Invented impact-field types and presence patterns, separate from numerical limits."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from runpy import run_path

seed = run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))["seed"]


def _invalid(legacy):
    # All examples are values that can occur in decoded JSON.
    yield "null", None
    yield "true", True
    yield "false", False
    yield "array", []
    yield "object", {}
    yield "nested_bool", {"value": [False]}
    yield "wrapped", ["0.0025"] if legacy else [Decimal("0.25")]
    yield "empty_text", ""
    if legacy:
        yield "integer", 0
        yield "fraction", Decimal("0.0025")
        yield "space", " 0.0025"
        yield "newline", "0.0025\n"
        yield "unicode", "０.００２５"
        yield "percent", "0.25%"
        yield "nan_text", "NaN"
        yield "short_decimal", ".0025"
        yield "bad_exponent", "25e-0004"
        yield "too_long", "0.0025" + "0" * 35
    else:
        yield "numeric_text", "0.25"
        yield "zero_text", "0"


def _payloads():
    """Name, entire impact projection, original acceptance, guard retention."""
    current, old = "priceImpact", "priceImpactPct"
    points, fraction = Decimal("0.25"), "0.0025"
    yield "points_only", {current: Decimal("0.375")}, True, True
    yield "integer_only", {current: 0}, True, True
    yield "float_only", {current: 0.125}, True, True
    yield "legacy_only", {old: fraction}, True, True
    yield "matching", {current: points, old: fraction}, True, True
    yield "both_absent", {}, False, False
    yield "both_null", {current: None, old: None}, False, False
    for name, invalid in _invalid(False):
        yield "points_only_" + name, {current: invalid}, False, False
        yield "points_extra_" + name, {current: invalid, old: fraction}, False, False
    for name, invalid in _invalid(True):
        yield "legacy_only_" + name, {old: invalid}, False, False
        # A null legacy value represents no extra claim under the round37 plan.
        yield "legacy_extra_" + name, {current: points, old: invalid}, True, invalid is None


def cases():
    for side in ("buy", "sale"):
        for key, payload, original, retained in _payloads():
            if not original:
                kind, why = "original_hold", "No usable impact under primary-field precedence"
            elif not retained:
                kind, why = "malformed", "Valid points mask malformed non-null legacy data"
            else:
                kind, why = "consistent", "Usable impact with no conflicting non-null field"
            row = seed(side + "_" + key, "keep" if retained else "hold", kind, why)
            leg = row[side]
            leg.pop("priceImpact", None)
            leg.pop("priceImpactPct", None)
            leg.update(deepcopy(payload))
            yield row


if __name__ == "__main__":
    from collections import Counter
    import re
    import sys

    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
    assert sys.flags.no_site and sys.dont_write_bytecode
    rows = list(cases())
    by_id = {r["id"]: r for r in rows}
    assert len(by_id) == len(rows) == 126
    assert len({repr((r["buy"], r["sale"])) for r in rows}) == len(rows)
    for side in ("buy", "sale"):
        indexed = {k.removeprefix(side + "_"): r for k, r in by_id.items() if k.startswith(side + "_")}
        assert Counter(r["kind"] for r in indexed.values()) == {
            "consistent": 6, "malformed": 17, "original_hold": 40}
        assert indexed["legacy_extra_null"]["expect"] == "keep"
        assert indexed["points_extra_null"]["expect"] == "hold"
        assert indexed["legacy_only_null"]["expect"] == "hold"
        assert indexed["legacy_extra_nested_bool"]["expect"] == "hold"
        assert "priceImpactPct" not in indexed["points_only"][side]
        assert "priceImpact" not in indexed["legacy_only"][side]
        assert indexed["legacy_extra_null"][side]["priceImpactPct"] is None
        for r in indexed.values():
            assert r["sale"]["inAmount"] == r["buy"]["otherAmountThreshold"]
            assert r["prior_buy"] is r["prior_sale"] is None
            assert (r["kind"] == "consistent") == (r["expect"] == "keep")
            q = r[side]
            pct = q.get("priceImpactPct")
            valid_text = (type(pct) is str and len(pct) <= 40 and
                          bool(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?", pct)))
            before = type(q["priceImpact"]) in (Decimal, int, float) if "priceImpact" in q else valid_text
            after = before and (pct is None or valid_text)
            assert before == (r["kind"] != "original_hold")
            assert after == (r["expect"] == "keep")
            if after and valid_text and "priceImpact" in q:
                assert Decimal(str(q["priceImpact"])) == Decimal(pct) * 100
    print(len(rows), "synthetic pairs", dict(Counter(r["kind"] for r in rows)))
