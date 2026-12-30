"""Wire-compatibility vectors only. No provider responses."""
import codecs
from decimal import Decimal
import json

ENCODINGS = (
    ("utf-8", codecs.BOM_UTF8),
    ("utf-16-le", codecs.BOM_UTF16_LE),
    ("utf-16-be", codecs.BOM_UTF16_BE),
    ("utf-32-le", codecs.BOM_UTF32_LE),
    ("utf-32-be", codecs.BOM_UTF32_BE),
)
DOCS = {
    "literal": '{"label":"\u96ea\U0001f9ea","priceImpact":-0.2500}',
    "escaped": r'{"la\u0062el":"\u96ea\ud83e\uddea","priceImpact":-0.2500}',
    "controls": r'{"label":"\"\\\/\b\f\n\r\t\u0000\ufeff"}',
    "isolated_escape": r'{"label":"\ud800x\udfff"}',
    "isolated_wire": '{"label":"\ud800x\udfff"}',
}


def cases():
    for codec, marker in ENCODINGS:
        tag = codec.replace("-", "")
        for with_bom in (False, True):
            prefix = marker if with_bom else b""
            name = tag + ("_bom" if with_bom else "_plain")
            for kind, doc in DOCS.items():
                body = prefix + doc.encode(codec, errors="surrogatepass")
                yield name + "_" + kind, body, True, True
            wire = prefix + DOCS["literal"].encode(codec)
            yield name + "_truncated", wire[:-1], False, False
        yield tag + "_double_bom", marker * 2 + DOCS["literal"].encode(codec), False, False
    for tag, raw in (
        ("continuation", b"\x80"), ("overlong", b"\xc0\xaf"), ("incomplete", b"\xe2\x82"),
        ("too_large", b"\xf4\x90\x80\x80"), ("invalid_start", b"\xff"),
        ("bad_escape", br"\ud8xx"), ("short_escape", br"\u123"), ("raw_nul", b"\0"),
    ):
        yield "utf8_" + tag, b'{"label":"' + raw + b'"}', False, False
    for codec, marker in ENCODINGS[-2:]:
        order = "little" if codec.endswith("le") else "big"
        body = marker + '{"label":"'.encode(codec) + (0x110000).to_bytes(4, order) + '"}'.encode(codec)
        yield codec.replace("-", "") + "_too_large", body, False, False


if __name__ == "__main__":
    import ast
    from hashlib import sha256
    from pathlib import Path
    import sys

    assert sys.version_info[:2] == (3, 12) and __debug__
    src = Path(__file__).resolve().parents[3] / "steps/screen/refined/data/market_checks.py"
    code = src.read_bytes()
    assert sha256(code).hexdigest() == "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
    text = ast.unparse(ast.parse(code))
    assert "body = bytearray()" in text
    assert "json.loads(body, object_pairs_hook=_unique, parse_float=Decimal if url == QUOTE else float)" in text
    rows = list(cases())
    assert len(rows) == len({r[0] for r in rows}) == len({r[1] for r in rows}) == 75
    for name, wire, old, new in rows:
        assert old == new and len(wire) <= 196608
        results = []
        for cls in (bytes, bytearray):
            try:
                data = json.loads(cls(wire), object_pairs_hook=dict, parse_float=Decimal)
            except ValueError:
                assert not old, name
            else:
                assert old and type(data) is dict, name
                results.append(data)
                if "_isolated_" in name:
                    assert data["label"] == "\ud800x\udfff"
                elif name.endswith("_controls"):
                    assert data["label"] == '"\\/\b\f\n\r\t\0\ufeff'
                else:
                    assert data["label"] == "\u96ea\U0001f9ea"
                    assert data["priceImpact"].as_tuple() == Decimal("-0.2500").as_tuple()
        if old:
            assert len(results) == 2 and results[0] == results[1]
    print("75 wire bodies, 50 accepted (20 surrogate edges), 25 rejected. Both byte container types checked.")
