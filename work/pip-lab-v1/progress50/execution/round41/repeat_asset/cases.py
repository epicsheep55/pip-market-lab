"""Invented UTF-8 JSON names. Retain spelling and duplicate member boundaries."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


def _payloads():
    # Key spellings are JSON source text between quotes. Never round-trip
    # through a dictionary, which would erase repeat names before testing.
    equivalent = (
        ("literal", "priceImpact", "priceImpact"),
        ("empty", "", ""),
        ("ascii", "feeBps", r"\u0066eeBps"),
        ("slash", "a/b", r"a\/b"),
        ("quote", r"a\"b", r"a\u0022b"),
        ("backslash", r"a\\b", r"a\u005Cb"),
        ("tab", r"\t", r"\u0009"),
        ("bmp", "\u00e9", r"\u00E9"),
        ("surrogate", "\U0001f600", r"\uD83D\uDE00"),
        ("surrogate_lower", r"\ud83d\ude00", "😀"),
        ("surrogate_case", r"\uD83D\uDE00", r"\ud83d\ude00"),
    )
    distinct = (
        ("capital", "amount", "Amount"),
        ("composed", "\u00e9", r"e\u0301"),
        ("kelvin", "K", r"\u212A"),
        ("width", "A", r"\uFF21"),
        ("script", "a", r"\u0430"),
        ("space", "label", "label "),
        ("escape_text", r"\\u0061", "a"),
        ("scalar", r"\uD83D\uDE01", "\U0001f600"),
        ("variation", "\u2764", r"\u2764\uFE0F"),
    )
    for valid, pairs in ((False, equivalent), (True, distinct)):
        for name, a, b in pairs:
            item = '{"' + a + '":1,"' + b + '":2}'
            yield name + "_root", item, valid
            yield name + "_nested", '{"routePlan":[{},{"swapInfo":' + item + '}]}', valid
            yield name + "_arrays", '{"other":[[0,[{"field":' + item + '}]]]}', valid
    yield "equal_values", '{"k":1,"k":1}', False
    yield "nonadjacent", '{"k":null,"middle":{"k":0},"k":true}', False
    yield "ancestor", '{"k":1,"nested":{"k":2}}', True
    yield "siblings", r'{"buy":{"k":1},"sale":{"\u006B":2}}', True
    yield "array_siblings", r'{"rows":[{"k":1},{"\u006b":2}]}', True
    yield "scalar_siblings", '{"rows":[{"😀":1},{"\\uD83D\\uDE00":2}]}', True


def cases():
    for name, text, valid in _payloads():
        yield name, text.encode("utf-8"), valid, valid


def _test():
    path = Path(__file__).resolve().parents[3] / "steps/screen/refined/data/market_checks.py"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
    tree = ast.parse(raw)
    hook, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_unique"]
    assert "len(obj) != len(rows)" in ast.unparse(hook)
    assert "object_pairs_hook=_unique" in ast.unparse(tree)

    # Independent check on the decoded member sequence of every object. Never
    # throw in the callback: a malformed control must fail JSON parsing itself.
    corpus = list(cases())
    assert len({r[0] for r in corpus}) == len({r[1] for r in corpus}) == len(corpus) == 66
    for name, body, old, new in corpus:
        repeats = []

        def inspect(pairs):
            seen = set()
            for key, _ in pairs:
                if key in seen:
                    repeats.append(key)
                seen.add(key)
            return dict(pairs)

        obj = json.loads(body, object_pairs_hook=inspect, parse_float=Decimal)
        assert type(obj) is dict and old is new and len(repeats) == int(not old), name
        if old and name.endswith("_root"):
            assert list(obj.values()) == [1, 2]
    assert sum(r[2] for r in corpus) == 31
    print("66 distinct inputs: 35 duplicate-name refusals, 31 valid controls")


if __name__ == "__main__":
    _test()
