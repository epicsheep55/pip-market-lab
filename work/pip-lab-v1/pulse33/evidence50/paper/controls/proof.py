"""Offline, invented packets only. Never import the reader or execute its module body."""

import ast
import datetime as dt
from hashlib import sha256
import json
import math
from pathlib import Path
import re


PIN = "1641992b9feba24969b0fb47a9ead8459df0331c1d4a135b477827a2a15366f3"
REV = "652b1e2ed2d5af77223b71c67f73f3f91da59277d54cff4541e4760027bc96cf"


def _pure(revised):
    path = "Revision.txt" if revised else "ReaderSource.txt"
    raw = Path(__file__).resolve().parents[1].joinpath(path).read_bytes()
    if sha256(raw).hexdigest() != (REV if revised else PIN):
        raise ValueError("source changed")
    defs = {f.name: f for f in ast.parse(raw).body if isinstance(f, ast.FunctionDef)}
    parts = [defs[n] for n in ("must", "valid_text", "safeval", "quote_fields", "news_fields")]

    def fragment(signature, statements):
        fn = ast.parse("def " + signature + ": pass").body[0]
        fn.body = statements
        parts.append(fn)

    # Just the public text decoder's successful return, the post-call envelope
    # checks and the four local clock statements. No method or transport calls.
    if revised:
        # Bind math in advance, exposing no import or other system primitive.
        defs["sane_number"].body = defs["sane_number"].body[1:]
        parts.extend(defs[k] for k in ("sane_number", "bad_constant", "unique_pairs", "decode"))
    else:
        fragment("decode(raw)", defs["market"].body[8].body)
    fragment("unpack(d,k)", defs["read"].body[1:])
    fragment("clock(c,cs,mode,tag,result)", defs["capture"].body[8].body[3:8 if revised else 7])
    builtins = dict(abs=abs, all=all, dict=dict, float=float, int=int, isinstance=isinstance,
                    len=len, list=list, set=set, str=str, type=type, bool=bool, bytes=bytes, ValueError=ValueError)
    env = dict(__builtins__=builtins, re=re, dt=dt, json=json, math=math)
    exec(compile(ast.Module(parts, type_ignores=[]), "<pinned packet checks>", "exec"), env)
    return env


def _exercise(revised):
    f = _pure(revised)
    groups = dict(valid=[], rejected=[], masked=[], accepted_malformed=[])

    def check(group, name, condition):
        if not condition:
            raise AssertionError(name)
        groups[group].append(name)

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError:
            groups["rejected"].append(name)
        else:
            raise AssertionError(name)

    observed = "2028-02-29T12:00:00Z"
    ns = int(dt.datetime.fromisoformat(observed).timestamp()) * 10**9
    impossible = "2028-02-30T12:00:00Z"
    future = "2028-03-02T12:00:00Z"

    def tag(value):
        if type(value) is not int or value != ns:
            raise AssertionError("unexpected synthetic instant")
        return observed

    def clock(fields, mode="entry", tool="get_clock"):
        packet = ('{"_alpaca_mcp_security":{"tool_name":"' + tool + '"},"data":{' + fields + '}}')
        data = f["unpack"](f["decode"](packet), "get_clock")
        result = {}
        f["clock"](data, ns, mode, tag, result)
        return result["is_open"]

    now = '"timestamp":"' + observed + '"'
    good = now + ',"is_open":true'
    bad = '"timestamp":"' + impossible + '"'
    check("valid", "fresh_open", clock(good))
    check("valid", "inclusive_30s", clock('"timestamp":"2028-02-29T12:00:30Z","is_open":true'))
    reject("wrong_tool", clock, good, "entry", "other")
    reject("closed_entry", clock, now + ',"is_open":false')
    reject("truthy_integer_entry", clock, now + ',"is_open":1')
    reject("invalid_clock_day", clock, bad + ',"is_open":true')
    reject("naive_clock", clock, '"timestamp":"2028-02-29T12:00:00","is_open":true')
    reject("clock_outside_tolerance", clock, '"timestamp":"2028-02-29T12:00:31Z","is_open":true')
    reject("duplicate_bad_time_last", clock, good + ',' + bad)
    reject("duplicate_closed_last", clock, good + ',"is_open":false')
    for name, fields in (("duplicate_good_time_last", bad + ',' + good),
                         ("duplicate_open_last", '"is_open":false,' + good),
                         ("open_with_clock_error", good + ',"error":"synthetic"')):
        if revised:
            reject(name, clock, fields)
        else:
            check("accepted_malformed", name, clock(fields))
    if revised:
        reject("check_coerces_string_to_closed", clock, now + ',"is_open":"true"', "check")
    else:
        check("masked", "check_coerces_string_to_closed", clock(now + ',"is_open":"true"', "check") is False)
    for name, stamp in (("invalid_offset", "2028-02-29T13:14:00+00:74"),
                        ("plus_30s_one_ns", "2028-02-29T12:00:30.000000001Z")):
        check("accepted_malformed", name, clock('"timestamp":"' + stamp + '","is_open":true'))
    reject("plus_30s_one_us", clock, '"timestamp":"2028-02-29T12:00:30.000001Z","is_open":true')

    quote = {"ap": 11, "bp": 10, "as": 20, "bs": 30, "t": observed}

    def project(changes):
        return f["quote_fields"]({"quotes": {"AAA": dict(quote, **changes)}}, ["AAA"])["quotes"]["AAA"]

    check("valid", "ordinary_quote", project({})["ap"] == 11)
    for name, page in (
        ("wrong_roster", {"quotes": {"BBB": quote}}),
        ("page_feed", {"quotes": {"AAA": quote}, "feed": "other"}),
        ("quote_page_error", {"quotes": {"AAA": quote}, "error": "synthetic"}),
    ):
        reject(name, f["quote_fields"], page, ["AAA"])
    for name, value in (("nan", "NaN"), ("infinity", "Infinity"), ("negative_infinity", "-Infinity"),
                        ("boolean", "true")):
        raw = '{"ap":' + value + '}'
        if revised and value != "true":
            reject(name, f["decode"], raw)
        else:
            check("masked", name, project(f["decode"](raw))["ap"] is None)
    for name, changes in (
        ("invalid_quote_date", {"t": impossible}), ("future_quote", {"t": future}),
        ("crossed_price", {"bp": 12}), ("negative_ask", {"ap": -1}),
        ("negative_size", {"as": -3}), ("conflicting_row_feed", {"feed": "other"}),
        ("conflicting_row_symbol", {"symbol": "BBB"}), ("conflicting_currency", {"currency": "EUR"}),
    ):
        q = project(changes)
        check("accepted_malformed", name, all(q[k] == v for k, v in changes.items()))

    item = dict(id=1, source="synthetic", symbols=["AAA"], created_at=observed, updated_at=observed)
    news = f["news_fields"]
    check("valid", "ordinary_news", news({"news": [item]})["news"] == [item])
    reject("oversize_news", news, {"news": [item] * 51})
    reject("news_page_error", news, {"news": [item], "message": "synthetic"})
    for name, changes in (("invalid_news_date", {"created_at": impossible}),
                          ("update_before_creation", {"updated_at": "2028-02-28T12:00:00Z"}),
                          ("future_creation", {"created_at": future, "updated_at": future})):
        altered = dict(item, **changes)
        check("accepted_malformed", name, news({"news": [altered]})["news"] == [altered])
    pair = [item, dict(item, symbols=["BBB"])]
    check("accepted_malformed", "conflicting_news_id", news({"news": pair})["news"] == pair)
    return dict(checks=sum(map(len, groups.values())), **groups, source_sha256=REV if revised else PIN)


def proof():
    original, revision = _exercise(False), _exercise(True)
    return dict(checks=original["checks"] + revision["checks"], original=original, revision=revision,
                duplicate_rule="Default JSON decoding keeps the last key before clock validation. Revision rejects duplicate keys.",
                scope="Synthetic capture checks only. No downstream eligibility or source access established.")
