"""PIP-461. Pinned impact checks only. No application or transport imports."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re


# All five hashes were measured on installed sources at the initial review.
# The archived copies matched byte-for-byte and remain stable across updates.
BASE = Path(__file__).resolve().parents[3] / "progress50/steps/screen/before"
PINS = {
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "data/market_checks.py": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "tests/test_entry_quotes.py": "82f5fd4cd923f68ffbc5cf4470160d969f0c10e4d4c651d6a9a66b7bb979b4a6",
    "tests/test_route_preview.py": "bee751d254172092ef18c16ee5ccf3511beab44f2ae3f1eee76cb20250e38f0a",
}


def pinned(name):
    raw = (BASE / name).read_bytes()
    assert sha256(raw).hexdigest() == PINS[name], name
    return ast.parse(raw)


class Refused(ValueError):
    pass


class AboveLimit(Refused):
    pass


def isolated():
    assert "parse_float=Decimal if url == QUOTE else float" in ast.unparse(pinned("data/market_checks.py"))
    assert "test_fallback_ratio_uses_percentage_points" in ast.unparse(pinned("tests/test_entry_quotes.py"))
    test = ast.unparse(pinned("tests/test_route_preview.py"))
    assert "test_unsafe_replies_cannot_reuse_a_fresh_pair_or_request_an_alternative" in test
    assert "priceImpactPct='0.0002e0'" in test
    entry, = [n for n in pinned("data/entry_quotes.py").body if getattr(n,"name",None) == "_impact"]
    preview, = [n for n in pinned("data/route_preview.py").body if getattr(n,"name",None) == "measure"]
    # Preserve only the ratio check ending before any downstream decoding.
    start = next(i for i,n in enumerate(preview.body) if ast.unparse(n).startswith("ratio = "))
    end = next(i for i,n in enumerate(preview.body) if isinstance(n,ast.Try))
    ratio = preview.body[start:end]
    assert len(ratio) == 3 and isinstance(ratio[-1],ast.With)
    wrapper = ast.parse("def preview_impact(data):\n    return percent").body[0]
    wrapper.body[0:0] = ratio
    module = ast.Module(body=[entry,wrapper],type_ignores=[])
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Await)) for n in ast.walk(module))
    # Replace only the text formatter with a marker. Classification uses the
    # original comparisons and preserves the exact Decimal cap check.
    ns = dict(Decimal=Decimal, localcontext=localcontext, re=re, MAX_SLIPPAGE_PCT=1,
              Unavailable=Refused, ImpactLimit=AboveLimit, impact_text=lambda x:"over",
              _impact_text=lambda x:"over")
    exec(compile(module,"isolated impact expressions","exec"),ns)
    return ns["_impact"], ns["preview_impact"]


def status(fn, raw, parser):
    try:
        x = fn(json.loads("{" + raw + "}",parse_float=parser))
    except Refused as exc:
        return "over" if isinstance(exc,AboveLimit) or str(exc) == "over" else "hold"
    if x > 1:
        return "over"
    return str(Decimal(str(x)).normalize())


def check():
    order,preview = isolated()
    cases = [
        ('"priceImpact":-0.25', "0.25","hold"),
        ('"priceImpact":1', "1","hold"),
        ('"priceImpact":-1.00000000000000001', "over","hold"),
        ('"priceImpact":"-0.25"', "hold","hold"),
        ('"priceImpactPct":"-0.0025"', "0.25","0.25"),
        ('"priceImpactPct":"-0.01"', "1","1"),
        ('"priceImpactPct":"0.010000000000000001"', "over","over"),
        ('"priceImpactPct":-0.0025', "hold","hold"),
        ('"priceImpactPct":"0.0002e0"', "0.02","hold"),
        ('"priceImpactPct":"0.2 "', "hold","hold"),
        ('"priceImpact":-0.25,"priceImpactPct":"-0.0025"', "0.25","0.25"),
        ('"priceImpact":0.25,"priceImpactPct":"0.0101"', "0.25","over"),
        ('"priceImpact":-1.01,"priceImpactPct":"-0.0025"', "over","0.25"),
        ('"priceImpact":0.25,"priceImpactPct":"-0.0025"', "0.25","0.25"),
        ('"priceImpact":null,"priceImpactPct":"0.0025"', "hold","0.25"),
        ('"priceImpact":0.25,"priceImpactPct":false', "0.25","hold"),
        ('"priceImpact":false', "hold","hold"),
        ('"priceImpact":101', "hold","hold"),
        ('"priceImpactPct":null', "hold","hold"),
        ('', "hold","hold"),
    ]
    for i,(raw,a,b) in enumerate(cases):
        assert status(order,raw,Decimal) == a, ("order",i)
        assert status(preview,raw,float) == b, ("preview",i)
    return {"cases":len(cases), "parser_checks":2*len(cases),
            "contradictory_cap_examples":2, "confirmed_valid_false_holds":0,
            "limit":"Preview checks end before downstream decoding. No provider response was observed.",
            "finding":"Order prefers numeric points. Preview checks the ratio. Each can ignore an opposing impact.",
            "recommendation":"Keep malformed or conflicting inputs on hold. Preserve the preview exponent refusal.",
            "pins":PINS, "verified_trades":0, "live_authority":False}


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
