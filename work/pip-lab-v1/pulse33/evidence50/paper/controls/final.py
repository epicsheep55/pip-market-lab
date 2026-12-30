"""Offline boundary probes using only pinned validation statements and invented inputs."""

import ast
import datetime as dt
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
import re


PIN = "f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03"


def _pure():
    raw = Path(__file__).resolve().parents[1].joinpath("Candidate.txt").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("candidate bytes changed")
    f = {n.name: n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}
    # Math is supplied below. No imports or client functions enter the fragment.
    f["sane_number"].body = f["sane_number"].body[1:]
    parts = [f[name] for name in ("unique_pairs", "bad_constant", "sane_number", "decode",
                                  "must", "valid_text", "safeval", "quote_fields", "news_fields")]
    clock = ast.parse("def clock(c,cs,tag,result,mode): pass").body[0]
    clock.body = f["capture"].body[8].body[3:13]
    parts.append(clock)
    builtins = dict(abs=abs, all=all, dict=dict, float=float, int=int, isinstance=isinstance,
                    len=len, list=list, set=set, str=str, type=type, bool=bool, bytes=bytes,
                    ValueError=ValueError)
    env = dict(__builtins__=builtins, dt=dt, re=re, json=json, Decimal=Decimal, math=math)
    exec(compile(ast.Module(parts, type_ignores=[]), "<pinned local validation>", "exec"), env)
    return env


def proof():
    f = _pure()
    accepted, rejected, retained = [], [], []
    sec = 10**9
    base = int(dt.datetime(2028, 2, 29, 12, tzinfo=dt.UTC).timestamp()) * sec

    def tag(value):
        if type(value) is not int:
            raise AssertionError("mock expects exact nanoseconds")
        return value

    def clock(text, observed=base, opened=True):
        out = {}
        f["clock"](dict(timestamp="2028-02-29T" + text, is_open=opened), observed, tag, out, "entry")
        if out["is_open"] is not True or out["clock_seen"] != observed:
            raise AssertionError("unexpected clock output")
        return out["clock_utc"]

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name)

    def expect(name, ok, group=accepted):
        if not ok:
            raise AssertionError(name)
        group.append(name)

    for stamp, delta in (
        ("11:59:30Z", -30 * sec), ("11:59:30.000000001Z", -30 * sec + 1),
        ("11:59:59.999999999Z", -1), ("12:00:00.000000001Z", 1),
        ("12:00:29.999999999Z", 30 * sec - 1), ("12:00:30Z", 30 * sec),
        ("12:59:00+00:59", 0), ("11:01:00-00:59", 0), ("13:14:00+01:14", 0),
    ):
        expect(stamp, clock(stamp) == base + delta)
    for stamp in ("11:59:29.999999999Z", "12:00:30.000000001Z", "13:14:00+00:74",
                  "10:46:00-00:74", "13:00:00+00:60", "11:00:00-00:60",
                  "12:00:00+24:00", "12:00:00.0000000000Z", "12:00:00"):
        reject(stamp, clock, stamp)
    reject("observed_one_ns_early", clock, "12:00:30Z", base - 1)
    reject("observed_one_ns_late", clock, "11:59:30Z", base + 1)
    reject("nonboolean_session", clock, "12:00:00Z", base, 1)
    reject("duplicate", f["decode"], '{"data":{"is_open":false,"is_open":true}}')

    def number(token):
        return f["decode"]('{"ap":' + token + '}')["ap"]

    for text in ("0.1", "1.23000", "3.125e-2", "-0.0", "9007199254740993"):
        expect(text, Decimal(str(number(text))) == Decimal(text))
    for text in ("NaN", "Infinity", "-Infinity", "1e400", "1e-400",
                 "0.10000000000000001", "9007199254740993.0"):
        reject(text, number, text)
    expect("over_limit_integer_masked", f["safeval"](number("9007199254740993")) is None)
    expect("boolean_masked", f["safeval"](True) is None)
    for key in ("error", "errors", "code", "message"):
        reject("quote_" + key, f["quote_fields"], {"quotes": {"AAA": {key: 1}}}, ["AAA"])
        reject("news_" + key, f["news_fields"], {"news": [{key: 1}]})

    invalid = "2028-02-30T12:00:00Z"
    row = dict(ap=-1, bp=3, currency="EUR", symbol="BBB", t=invalid)
    captured = f["quote_fields"]({"quotes": {"AAA": row}}, ["AAA"])["quotes"]["AAA"]
    expect("conflicting_quote", all(captured[k] == v for k, v in row.items()), retained)
    expect("impossible_news_date",
           f["news_fields"]({"news": [{"created_at": invalid}]})["news"][0]["created_at"] == invalid,
           retained)
    return dict(checks=len(accepted) + len(rejected) + len(retained), source_sha256=PIN,
                accepted=accepted, rejected=rejected, retained=retained,
                scope="Local clock and decimal round-trip guards. Row-level eligibility remains separate.")
