"""Synthetic checks against a pinned, isolated copy of the upstream pure quote gate."""
import ast
from collections import Counter
import datetime as dt
from decimal import Decimal as D
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re

SOURCE = Path(__file__).resolve().parents[3] / "operator" / "iex.py"
NS = 10**9
DAY = (dt.date(2026, 12, 30) - dt.date(1970, 1, 1)).days * 86400 * NS
SEEN = DAY + (17 * 3600 + 38 * 60 + 40) * NS
NASDAQ = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
REVIEW = {"SPY": ("ARCX", "B"), "VNQ": ("ARCX", "B"), "TEVA": ("XNYS", "A")}
MARKETS = {s: ("XNAS", "C") for s in NASDAQ} | REVIEW


def upstream():
    source = SOURCE.read_bytes()
    assert sha256(source).hexdigest() == "5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6"
    names = {"count_ns", "stamp", "clock_check", "value", "parse_quotes", "regular_clock",
             "decode", "unique", "bad_number"}
    constants = {"PRIMARY", "REVIEW_ONLY", "TAPES", "SYMBOLS", "STAMP", "SECOND", "MAX_AGE"}
    body = []
    for n in ast.parse(source).body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            body.append(n)
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in constants:
            body.append(n)
        elif isinstance(n, ast.Expr) and ast.unparse(n).startswith("PRIMARY.update("):
            body.append(n)
    env = {"D": D, "dt": dt, "re": re, "json": json}
    exec(compile(ast.Module(body=body, type_ignores=[]), "<quote-gate>", "exec"), env)
    assert names | constants <= env.keys()
    assert sorted(MARKETS) == list(env["SYMBOLS"]) and set(REVIEW) == env["REVIEW_ONLY"]
    assert all((env["PRIMARY"][s], env["TAPES"][env["PRIMARY"][s]]) == MARKETS[s] for s in MARKETS)
    return env


def tag(ns):
    seconds, tail = divmod(ns - DAY, NS)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"2026-12-30T{h:02}:{m:02}:{s:02}.{tail:09}Z"


def parse_tag(text):
    # Fixtures stay within one winter day. Do not infer a calendar for other dates.
    if type(text) is not str:
        raise ValueError
    m = re.fullmatch(r"2026-12-30T([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,9}))?(?:Z|\+00:00)", text)
    if not m:
        raise ValueError
    h, minute, sec, nanos = m.groups()
    return DAY + ((int(h) * 60 + int(minute)) * 60 + int(sec)) * NS + int((nanos or "").ljust(9, "0"))


def fixture(symbol="AAPL"):
    primary, tape = MARKETS[symbol]
    return {"S": symbol, "symbol": symbol, "country": "US", "feed": "iex", "currency": "USD",
            "primary": primary, "venue": "IEX", "z": tape, "t": tag(SEEN - NS),
            "ax": "V", "bx": "V", "bp": 799, "ap": 801, "bs": 1, "as": 1, "c": ["R"]}


def oracle(symbol, q, seen):
    """First gate label plus exact additional screen, without execution or selection."""
    primary, tape = MARKETS[symbol]
    optional = {"S": symbol, "symbol": symbol, "country": "US", "feed": "iex", "currency": "USD"}
    if type(q) is not dict or any(k in q and q[k] != x for k, x in optional.items()):
        return "identity", False
    if (q.get("primary", primary), q.get("venue", "IEX"), q.get("z")) != (primary, "IEX", tape):
        return "listing or tape", False
    if (q.get("ax"), q.get("bx")) != ("V", "V"):
        return "venue", False
    try:
        event = parse_tag(q.get("t"))
    except ValueError:
        return "time", False
    age = seen - event
    if not 0 <= age <= 90 * NS:
        return ("old" if age > 0 else "future"), False
    if symbol in REVIEW:
        return "instrument under review", False
    if not DAY + 52200 * NS <= event <= seen < DAY + 75600 * NS:
        return "outside regular clock", False
    for k in ("bs", "as"):
        if type(q.get(k)) is not int or not 1 <= q[k] <= 10**9:
            return "price or depth", False
    for k in ("bp", "ap"):
        if type(q.get(k)) not in (int, float, D):
            return "price or depth", False
        v = D(str(q[k]))
        if not v.is_finite() or v.as_tuple().exponent < -10 or not D("1e-6") <= v <= 10**7:
            return "price or depth", False
    bid, ask = (Fraction(str(q[k])) for k in ("bp", "ap"))
    if ask <= bid:
        return "price or depth", False
    if q.get("c") != ["R"]:
        return "condition unverified", False
    spread = (ask - bid) / ((ask + bid) / 2)
    return "recent IEX", age <= 5 * NS and spread <= Fraction(25, 10000)


def cases():
    for s in MARKETS:
        yield s, fixture(s), SEEN
        for z in ("A", "B", "C"):
            if z != MARKETS[s][1]:
                yield s, fixture(s) | {"z": z}, SEEN
    base = fixture()
    for key in base:
        yield "AAPL", {k: v for k, v in base.items() if key != k}, SEEN
    yield "AAPL", {k: base[k] for k in ("bp", "ap", "bs", "as", "ax", "bx", "z", "t", "c")}, SEEN
    for q in (None, [], "AAPL", {}):
        yield "AAPL", q, SEEN
    for key, values in {
        "S": ("AMD", "aapl"), "symbol": ("GOOG", "AAPL "), "country": ("IL",),
        "primary": ("IEX", "XNYS", "XTAE"), "feed": ("sip", "IEX"), "venue": ("XNAS", "iex"),
        "currency": ("ILS", "usd"), "ax": ("X", "v", None), "bx": ("X", "v", None),
        "c": ([], ["R", "R"], ["R", "T"], "R", ["r"], None, ["T"]),
        "t": ("2026-12-30T17:38:39Z", "2026-12-30T17:38:39.1+00:00", tag(SEEN) + " ",
              "2026-12-30T17:38:40.0000000000Z", "2026-12-30T17:38:40-05:00",
              "2026-12-30T25:38:40Z", "2026-12-30T17:38:60Z", 0, None),
    }.items():
        for v in values:
            yield "AAPL", base | {key: v}, SEEN
    for k in ("bs", "as"):
        for v in (False, True, "1", -1, 0, 1.0, D(1), 10**9, 10**9 + 1):
            yield "AAPL", base | {k: v}, SEEN
    for k in ("bp", "ap"):
        for v in (False, True, None, "800", [], 0, -1, float("nan"), float("inf"), D("-Infinity"),
                  D("1e-7"), D("0.000001"), D("800.00000000001"), D("800.0000000000"),
                  10**7, 10**7 + 1):
            yield "AAPL", base | {k: v}, SEEN
    for ask in (798, 799, D("800.9999999999"), 801, D("801.0000000001"), 802):
        yield "AAPL", base | {"ap": ask}, SEEN
    for lag in (-1, 0, 1, 5*NS - 1, 5*NS, 5*NS + 1, 90*NS, 90*NS + 1):
        yield "AAPL", base | {"t": tag(SEEN - lag)}, SEEN
    for t in (DAY + 52200*NS, DAY + 75600*NS):
        for change in (-1, 0, 1):
            yield "AAPL", base | {"t": tag(t + change)}, t + change
    yield "AAPL", base | {"t": tag(DAY + 52200*NS - 1)}, DAY + 52200*NS
    yield "AAPL", base | {"t": tag(DAY + 75600*NS - 1)}, DAY + 75600*NS
    yield "SPY", fixture("SPY") | {"c": [], "ap": 0}, SEEN
    yield "SPY", fixture("SPY") | {"t": tag(SEEN + 1)}, SEEN


def run():
    api = upstream()
    seen = Counter()
    passes = 0
    display_errors = Counter()
    for symbol, q, receipt in cases():
        expected, accept = oracle(symbol, q, receipt)
        result = api["parse_quotes"]({"quotes": {symbol: q}}, receipt)
        row, = (r for r in result["rows"] if r["symbol"] == symbol)
        assert row["status"] == expected and row["eligible"] is False
        assert result["recent"] == (expected == "recent IEX") and result["orders"] == 0
        assert sum(r["status"] == "missing" for r in result["rows"]) == 20
        seen[expected] += 1
        passes += accept
        if expected == "recent IEX":
            assert (row["bid_round_lots"], row["ask_round_lots"]) == (q["bs"], q["as"])
            assert parse_tag(row["source_utc"]) == parse_tag(q["t"])
            if not accept and row["age_ms"] <= 5000 and D(row["spread_bps"]) <= 25:
                display_errors["age" if receipt - parse_tag(q["t"]) > 5*NS else "spread"] += 1
    assert display_errors == {"age": 1, "spread": 1}
    malformed = 0
    for payload in (None, [], {}, {"quotes": []}, {"quotes": {"AAPL ": {}}},
                    {"quotes": {}, "feed": "sip"}, {"error": None, "quotes": {}},
                    {"message": "no", "quotes": {}}, {"code": 0, "quotes": {}}):
        try:
            api["parse_quotes"](payload, SEEN)
        except ValueError:
            malformed += 1
    for raw in (b'{"quotes":{},"quotes":{}}', b'{"bp":1,"bp":2}', b'{"ap":NaN}', b'[]'):
        try:
            api["decode"](raw)
        except ValueError:
            malformed += 1
    assert malformed == 13
    assert api["parse_quotes"]({"quotes": {}}, SEEN)["recent"] == 0
    return {"synthetic_rows": seen.total(), "upstream": dict(seen), "paper_screen": passes,
            "display_false_positives": dict(display_errors), "malformed_rejected": malformed,
            "research_only": True, "orders": 0}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
