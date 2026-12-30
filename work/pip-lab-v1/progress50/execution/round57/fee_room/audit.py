"""PIP-415. Synthetic direct impact, legacy agreement and exact decimal boundaries."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json


_ABSENT = object()


def _cases():
    # The current field is injected as an exact JSON lexeme, never through float.
    for sign, flip in (("", "-"), ("-", "")):
        for number in ("0", "0.000001", "0.999999999999999999", "1", "1e0",
                       "1.000000000000000001", "1.0000000000000002"):
            literal = sign + number
            ok = abs(Fraction(literal)) <= 1
            yield "cap", literal, _ABSENT, ok, ok
        for width in (63, 64, 65):
            literal = sign + "1e-" + str(width - 2 - len(sign))
            assert len(format(Decimal(literal), "f")) == width
            yield "width", literal, _ABSENT, True, width <= 64
        for value, legacy, allowed in (
            ("0.25", sign + "0.0025", True),
            ("0.25", sign + "2.50e-3", True),
            ("0.25", sign + "0.00250001", True),
            ("0.25", sign + "0.00250001000000000000001", False),
            ("0.25", sign + "0.25", False),
            ("0.0000001", flip + "0.000000001", False),
            ("1", sign + "0.00999999", True),
            ("1", sign + "0.010000000000000001", False),
            ("1.00000000000000001", sign + "0.01", False),
            ("1", None, True),
        ):
            if legacy is not None:
                v, ratio = Fraction(sign + value), 100 * Fraction(legacy)
                assert allowed == (max(abs(v), abs(ratio)) <= 1 and v * ratio >= 0
                                   and abs(v - ratio) <= Fraction(1, 1000000))
            yield "paired", sign + value, legacy, allowed, allowed
        yield "legacy_only", None, sign + "0.0025", True, False
    for invalid in ("null", "true", "false", '"0.25"', '""', "[]", "{}"):
        for legacy in (_ABSENT, "0.0025"):
            yield "bad_current", invalid, legacy, False, False
    for invalid in ("0.0025 ", "1e-0008", "NaN", 0.0025, False, [], {}):
        yield "bad_legacy", "0.25", invalid, False, False
    for nonfinite in ("NaN", "Infinity", "-Infinity"):
        yield "nonfinite", nonfinite, "0.0025", False, False
    yield "missing", None, _ABSENT, False, False


def _edit(body, literal, legacy):
    q = json.loads(body)
    assert q.pop("priceImpact") == 0.25
    q.pop("priceImpactPct", None)
    if legacy is not _ABSENT:
        q["priceImpactPct"] = legacy
    prefix = json.dumps(q, allow_nan=False, separators=(",", ":"))
    if literal is not None:
        prefix = prefix[:-1] + ',"priceImpact":' + literal + '}'
    return prefix.encode("utf-8")


def check(fixture, seal, adapt):
    groups, categories = Counter(), Counter()
    for side in ("buy", "sale"):
        for category, literal, legacy, old_ok, expected in _cases():
            trace = fixture()
            event = trace["events"][trace["candidates"][1][side]]
            assert event["phase"] == side
            event["body"] = _edit(event["body"], literal, legacy)
            saved = deepcopy(trace)
            result = adapt(trace, seal(trace))
            assert trace == saved
            assert result["calls"] == result["delay_ms"] == 0
            assert result["live_authority"] is result["admissible"] is False
            assert result["official_credit"] == result["verified_trades"] == 0
            rows = result["rows"]
            assert len(rows) == 3, (side, category)
            for index, row in enumerate(rows):
                assert row["kept"] is (index != 1 or old_ok), (side, category, "strict")
                assert row["body_ok"] is (index != 1 or expected), (side, category, "exact")
                assert row["state"] in ("unavailable", "pair_incomplete", "provisional")
                assert type(row["reasons"]) is list and row["reasons"]
                if row["body_ok"]:
                    assert row["amounts"] == dict(principal="500000", units="992600", back="486374")
                else:
                    assert row.get("amounts") is None
            groups["body_ok" if expected else "strict_only" if old_ok else "held"] += 1
            categories[category] += 1
    return dict(cases=sum(groups.values()), outcomes=dict(groups), groups=dict(categories),
                admissible=0, calls=0, official_credit=0)


if __name__ == "__main__":
    vectors = list(_cases())
    assert all(not body_ok or old_ok for _, _, _, old_ok, body_ok in vectors)
    print("Expected synthetic totals for both legs",
          dict(Counter("body_ok" if ok else "strict_only" if old else "held"
                       for _ in range(2) for _, _, _, old, ok in vectors)))
