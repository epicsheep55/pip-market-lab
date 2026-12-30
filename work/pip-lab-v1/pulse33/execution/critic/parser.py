"""Only compile local pure projections. No transport code, socket or collection."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re


TEAM = Path(__file__).resolve().parents[1]
def pure(path):
    names = {"require", "positive", "fieldset", "invalid", "decode", "parse_book"}
    parts = [x for x in ast.parse(path.read_bytes()).body if isinstance(x, ast.FunctionDef) and x.name in names]
    assert {x.name for x in parts} == names
    scope = dict(Decimal=Decimal, re=re, json=json, MARKETS=("BTC-USD", "ETH-USD", "SOL-USD"))
    exec(compile(ast.Module(body=parts, type_ignores=[]), "isolated projection", "exec"), scope)
    return scope


def controls():
    path = TEAM / "first-collector.py.txt"
    assert sha256(path.read_bytes()).hexdigest() == "9209474bd445b93bf17dd552343b117702ac883498c277afc247baf54ada129b"
    old = pure(path)
    parse = old["parse_book"]
    row = dict(timestamp="2000", microtimestamp="2000000000",
               asks=[["10", "3"], ["11", "6"]], bids=[["9", "2"], ["8", "4"]])
    seen = 2_001_000_000_000
    point = parse(row, "BTC-USD", seen)["point"]
    assert (point["ask"],point["ask_size"],point["bid"],point["bid_size"]) == ("10","3","9","2")
    mixed = dict(row, market_symbol="ethusd")
    assert parse(mixed, "BTC-USD", seen)["point"] == point
    revised = pure(TEAM / "collect.py")["parse_book"]
    assert revised(row, "BTC-USD", seen)["point"] == point
    try:
        revised(mixed, "BTC-USD", seen)
    except ValueError as err:
        assert str(err) == "book_schema"
    else:
        raise AssertionError("explicitly conflicting market admitted")
    stale = parse(row, "BTC-USD", 2_015_000_500_000)
    assert stale["age_ns"] == 15_000_500_000
    assert stale["point"]["seen_ms"] - stale["point"]["source_ms"] == 15_000
    bad = [dict(row, bids=[["10","2"]]), dict(row, asks=[["8","2"]]),
           dict(row, bids=[["9","2"],["9","3"]]), dict(row, asks=row["asks"][::-1]),
           dict(row, bids=row["bids"][::-1]), dict(row, asks=[["10",0]]),
           dict(row, error="held"), dict(row, timestamp="1999"), dict(row, microtimestamp=True)]
    for item in bad:
        try:
            parse(item,"BTC-USD", seen)
        except ValueError:
            continue
        raise AssertionError("malformed record")
    try:
        old["decode"](br'{"bids":[],"\u0062ids":[]}')
    except ValueError as err:
        assert str(err) == "duplicate_field"
    else:
        raise AssertionError("escaped duplicate")
    return dict(original_identity_conflict_ignored=True, revised_identity_conflict_rejected=True,
                ms_age_understatement_ns=500_000,
                original_parser_rejections=len(bad)+1)
