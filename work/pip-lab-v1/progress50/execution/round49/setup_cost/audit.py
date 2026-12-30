"""Offline JSON wire fidelity. No request or coroutine execution."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path

SCREEN = Path(__file__).resolve().parents[3] / "steps/screen"
PINS = {
    "before": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "strict": "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b",
}
LIMIT = 196608


def source(version):
    raw = (SCREEN / version / "data/market_checks.py").read_bytes()
    assert sha256(raw).hexdigest() == PINS[version]
    tree = ast.parse(raw)
    text = ast.unparse(tree)
    assert "_LIMIT = 196608" in text and "if len(body) > _LIMIT:" in text
    assert "0 <= int(r.headers.get('content-length', '0')) <= _LIMIT" in text
    assert "body = bytearray()" in text and "object_pairs_hook=_unique" in text
    assert "if not isinstance(data, dict)" in text
    if version == "strict":
        assert "parse_float=_order_decimal, parse_constant=_order_constant" in text
    else:
        assert "parse_float=Decimal if url == QUOTE else float" in text


def unique(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError
        out[key] = value
    return out


def refuse(_):
    raise ValueError


def oracle(raw, strict):
    if len(raw) > LIMIT:
        return None
    try:
        with localcontext():
            obj = json.loads(raw, object_pairs_hook=unique, parse_float=Decimal,
                             **({"parse_constant": refuse} if strict else {}))
        return obj if type(obj) is dict else None
    except (ValueError, ArithmeticError):
        return None


def vectors():
    yield "escaped_duplicate", br'{"route":[{"label":"A","lab\u0065l":"B"}]}', False, False
    yield "equal_duplicate", b'{"a":[{"q":{"v":1,"v":1}}]}', False, False
    yield "different_levels", b'{"a":[{"v":1},{"v":1}],"v":1}', True, True
    for word in (b"NaN", b"Infinity", b"-Infinity"):
        yield "bare_" + word.decode(), b'{"meta":[{"q":' + word + b'}]}', True, False
        yield "text_" + word.decode(), b'{"meta":[{"q":"' + word + b'"}]}', True, True
    for tag, digits in (
        ("tiny_excess", b"1." + b"0" * 120 + b"1"),
        ("signed_zero", b"-0.0000000"),
        ("tiny", b"8.00100e-99999"),
        ("large", b"8.00100e+99999"),
        ("long", b"9." + b"123400" * 4096),
    ):
        yield tag, b'{"priceImpact":' + digits + b'}', True, True
    for offset in (-1, 0, 1):
        yield f"size_{offset}", b'{"x":"' + b"x" * (LIMIT - 8 + offset) + b'"}', offset <= 0, offset <= 0
    yield "truncated_object", b'{"route":[{"v":1}]', False, False
    yield "truncated_character", b'{"label":"\xe2\x82"}', False, False
    yield "trailing_fragment", b'{"q":1}{"q"', False, False


def check(fixture, seal, review):
    for version in PINS:
        source(version)
    cases = list(vectors())
    assert len(cases) == 20
    for name, wire, old, new in cases:
        for strict, expected in ((False, old), (True, new)):
            obj = oracle(wire, strict)
            assert (obj is not None) == expected, name
            if obj and "priceImpact" in obj:
                assert obj["priceImpact"].as_tuple() == Decimal(wire.split(b":")[1][:-1].decode()).as_tuple()
    results = []

    def probe(label, mutate, expect, splice=False):
        t = fixture()
        prior = seal(t) if splice else None
        event = t["events"][4]
        assert event["candidate"] == "C" and event["phase"] == "buy"
        body = mutate(event["body"].rstrip())
        event["body"] = body
        out = review(t, prior if splice else seal(t))
        assert out["calls"] == out["delay_ms"] == 0
        if expect:
            assert out["kept"] == ["A", "B", "C"], (label, out["held"])
        else:
            assert "C" not in out["kept"], label
            if not splice:
                assert out["kept"] == ["A", "B"], (label, out["held"])
        results.append(expect)

    for name, wire, _, strict in cases:
        if name.startswith("size_"):
            size = len(wire)
            probe(name, lambda b: b + b" " * (size - len(b)), strict)
        elif name.startswith("truncated") or name == "trailing_fragment":
            probe(name, lambda b: b[:-1] + b',"synthetic":' + wire + b"}", False)
        else:
            probe(name, lambda b: b[:-1] + b',"synthetic":' + wire + b"}", strict)

    def impact(b, digits):
        row = json.loads(b)
        del row["priceImpact"]
        row.pop("priceImpactPct", None)
        return json.dumps(row).encode()[:-1] + b',"priceImpact":' + digits + b"}"

    for tag, digits, allowed in (
        ("at_cap", b"1." + b"0" * 121, True),
        ("above_cap", b"1." + b"0" * 120 + b"1", False),
        ("negative_above_cap", b"-1." + b"0" * 120 + b"1", False),
        ("near_below", b"0." + b"9" * 121, True),
    ):
        probe(tag, lambda b: impact(b, digits), allowed)
    probe("sealed_whitespace", lambda b: b + b" ", False, True)
    probe("new_whitespace", lambda b: b + b" ", True)
    assert len(results) == 26
    return dict(wire_vectors=20, independent_decoder_checks=40,
                shadow_cases=len(results), retained=sum(results), withheld=results.count(False),
                nested_duplicates=2, nonfinite_tokens=3, decimal_cap_cases=4, actual_byte_limits=3,
                raw_whitespace_splice_held=True, header_evidence=False)
