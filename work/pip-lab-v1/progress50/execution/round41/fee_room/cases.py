"""Synthetic JSON constants and literal-text controls at the decoder boundary."""
from decimal import Decimal
import json


def _vectors():
    for code, token in (("nan", "NaN"), ("inf", "Infinity"), ("neg_inf", "-Infinity")):
        for location, template in (
            ("root", " \t@\r\n"),
            ("array_root", "[0, @, 2]"),
            ("impact", '{"priceImpact":@,"routePlan":[]}'),
            ("amount", '{"priceImpact":0.01,"outAmount":@}'),
            ("unused_first", '{"unused":@,"priceImpact":0.02}'),
            ("unused_mid", '{"priceImpact":0.03,"unused":@,"ok":true}'),
            ("unused_last", '{"priceImpact":0.04,"unused":@}'),
            ("object", '{"priceImpact":0.05,"extra":{"note":@}}'),
            ("list_first", '{"extra":[@,2,3]}'),
            ("list_mid", '{"extra":[1,@,3]}'),
            ("list_last", '{"extra":[1,2,@]}'),
            ("list_object", '{"routePlan":[{"swapInfo":{"unused":@}}]}'),
            ("object_list", '{"metadata":{"history":[0,1,@]}}'),
            ("array_array", '{"unused":[[1],[2,[3,@]]]}'),
            ("deep", '{"priceImpact":0.06,"unused":' + '[{"x":' * 6 + "@" + "}]" * 6 + "}"),
            ("mixed", '{"label":"@","data":[true,null,{"unused":@}],"priceImpact":-0.07}'),
            ("key", '{@:"unquoted key"}'),
        ):
            yield code + "_" + location, template.replace("@", token), False
        for location, template in (
            ("string", '{"message":"@"}'),
            ("nested_string", '{"metadata":[{"unused":"@"}],"priceImpact":0.08}'),
            ("string_key", '{"@":-0.09,"unused":null}'),
            ("escaped_quote", r'{"note":"literal \"@\" inside quoted text"}'),
            ("json_text", r'{"note":"{\"value\":@}"}'),
        ):
            yield code + "_" + location, template.replace("@", token), True
        escaped = "".join("\\u%04x" % ord(c) for c in token)
        yield code + "_unicode", '{"note":"' + escaped + '"}', True
    yield "all_bare", '{"priceImpact":0.98,"unused":[NaN,Infinity,-Infinity]}', False
    yield "all_text", '{"labels":["NaN","Infinity","-Infinity"],"priceImpact":0.97}', True


def cases():
    """Frozen expectations. The old parser refuses nonobject roots and bare keys."""
    for name, text, new_ok in _vectors():
        old_ok = not name.endswith("_root") and name not in ("nan_key", "inf_key", "neg_inf_key")
        yield name, text.encode("utf-8"), old_ok, new_ok


def _reject_constant(token):
    raise ValueError("bare nonfinite constant")


def _object(body, strict):
    opts = dict(parse_constant=_reject_constant) if strict else {}
    try:
        return type(json.loads(body, parse_float=Decimal, **opts)) is dict
    except ValueError:
        return False


def _verify():
    vectors = list(cases())
    assert len({name for name, *_ in vectors}) == len(vectors)
    assert len({body for _, body, *_ in vectors}) == len(vectors)
    controls = newly_held = prior_holds = 0
    for name, body, old_ok, good in vectors:
        assert 0 < len(body) <= 196608 and type(body) is bytes
        assert type(good) is type(old_ok) is bool
        assert _object(body, True) == good, name
        before = _object(body, False)
        assert before == old_ok and (before or not good), name
        controls += good
        newly_held += before and not good
        prior_holds += not before
    assert (controls, newly_held, prior_holds) == (19, 43, 9)
    print(len(vectors), "cases", controls, "controls", newly_held,
          "new holds", prior_holds, "previous holds")


if __name__ == "__main__":
    _verify()
