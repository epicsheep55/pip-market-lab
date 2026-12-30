"""Independent synthetic quote review restricted to the second frozen version."""
import ast
from collections import Counter
import datetime as dt
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re


PIN = "b04feb209cce874acb8f6328408bc478f6d8e9c89ac1229f8b2f2f512f512391"
NS = 1_000_000_000
SYMBOLS = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE SPY TEVA TSEM TULP VNQ".split()
HELD = {"SPY": "ARCX", "TEVA": "XNYS", "VNQ": "ARCX"}
TAPE = {"XNAS": "C", "XNYS": "A", "ARCX": "B"}
RECENT, LISTING, OUTSIDE = "recent IEX", "listing or tape", "outside regular clock"
REVIEW = "instrument under review"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parser():
    source = (Path(__file__).resolve().parents[1]/"Candidate.txt").read_bytes()
    require(sha256(source).hexdigest() == PIN, "candidate changed")
    root = ast.parse(source)
    names = {"PRIMARY", "REVIEW_ONLY", "TAPES", "SYMBOLS", "STAMP", "SECOND", "MAX_AGE"}
    functions = {"count_ns", "stamp", "unique", "bad_number", "decode", "clock_check",
                 "value", "regular_clock", "parse_quotes"}
    subset = [n for n in root.body if
              (isinstance(n, ast.Assign) and n.targets[0].id in names)
              or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                  and ast.unparse(n.value.func) == "PRIMARY.update")
              or (isinstance(n, ast.FunctionDef) and n.name in functions)]
    scope = dict(dt=dt, D=Decimal, json=json, re=re)
    exec(compile(ast.Module(body=subset, type_ignores=[]), "quotes-only", "exec"), scope)
    require(list(scope["SYMBOLS"]) == SYMBOLS and scope["REVIEW_ONLY"] == set(HELD)
            and scope["MAX_AGE"] == 90*NS and scope["TAPES"] == TAPE, "scope")
    labels = {n.value for n in ast.walk(root) if isinstance(n, ast.Constant) and type(n.value) is str}
    require({"At receipt", "Within 90 seconds at quote receipt"} <= labels
            and any("Historical snapshot" in text for text in labels), "receipt labels")
    return scope["parse_quotes"], scope["decode"]


def tick(label):
    return int(dt.datetime.fromisoformat(label+"Z").timestamp())*NS


def stamp(t):
    s, ns = divmod(t, NS)
    return dt.datetime.fromtimestamp(s, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.")+f"{ns:09d}Z"


OPEN = tick("2026-12-30T14:30:00")


def sample(symbol="AAPL", event=OPEN):
    return {"S": symbol, "t": stamp(event), "ax": "V", "bx": "V", "bs": 1, "as": 1,
            "bp": 1, "ap": 2, "c": ["R"], "z": TAPE[HELD.get(symbol, "XNAS")]}


def check():
    read, decode = parser()
    single = Counter()

    def verify(quotes, expected, seen=OPEN):
        result = read(dict(quotes=quotes), seen)
        require(result["research_only"] is True and result["orders"] == 0 and
                result["requested"] == len(result["rows"]) == 21 and result["received"] == len(quotes)
                and result["recent"] == list(expected.values()).count(RECENT)
                and result["observed_utc"] == stamp(seen), "packet totals")
        for s, row in zip(SYMBOLS, result["rows"], strict=True):
            status = expected.get(s, "missing")
            require((row["symbol"], row["country"], row["currency"], row["primary"], row["venue"]) ==
                    (s, "US", "USD", HELD.get(s, "XNAS"), "IEX") and row["eligible"] is False
                    and row["status"] == status, "identity or disposition " + s)
            prices = {"bid", "ask", "spread_bps", "bid_round_lots", "ask_round_lots"}
            require(prices.intersection(row) == (prices if status == RECENT else set()), "price release")
        return result["rows"][0]

    def one(quote, status, seen=OPEN):
        row = verify({"AAPL": quote}, {"AAPL": status}, seen)
        single[status] += 1
        return row

    full = {s: sample(s) for s in SYMBOLS}
    verify(full, {s: REVIEW if s in HELD else RECENT for s in SYMBOLS})
    verify({}, {})
    verify({"AAPL": sample(), "MSFT": None, "NVDA": dict(sample("NVDA"), bx="Q")},
           {"AAPL": RECENT, "MSFT": "identity", "NVDA": "venue"})
    for change in (lambda q: dict(q, z="B" if q["z"] != "B" else "C"),
                   lambda q: {k: v for k, v in q.items() if k != "z"}):
        verify({s: change(q) for s, q in full.items()}, dict.fromkeys(SYMBOLS, LISTING))
    a = sample()
    for change in (dict(z="A"), dict(z="X"), dict(z=None), dict(primary="XNYS"), dict(venue="SIP")):
        one(dict(a, **change), LISTING)
    one({k: v for k, v in a.items() if k not in ("ax", "bx")}, "venue")
    for key in ("ax", "bx"):
        for v in (None, "Q", "C", ""):
            one(dict(a, **{key: v}), "venue")
    for c in (["@"], ["R", "@"], ["R", "R"], ["H"], ["R", "X"], ["R", None], "R", [], None):
        one(dict(a, c=c), "condition unverified")
    for change in (dict(S="MSFT"), dict(symbol="NVDA"), dict(S="aapl"),
                   dict(feed="sip"), dict(country="CA"), dict(currency="EUR")):
        one(dict(a, **change), "identity")
    for change in (dict(bp=0), dict(ap=1), dict(bp=3), dict(bs=True), {"as": 0}):
        one(dict(a, **change), "price or depth")
    for malformed in (None, "2026-12-30", "2026-12-30T14:30:00", "2026-12-30T14:30:00.0000000001Z",
                      "2026-12-30T09:30:00-05:00", "2026-02-29T14:30:00Z"):
        one(dict(a, t=malformed), "time")
    for body in (b'{"quotes":{"AAPL":{},"AAPL":{}}}', b'{"quotes":{"AAPL":{"t":1,"t":2}}}',
                 b'{"quotes":{"aapl":{}}}', b'{"feed":"sip","quotes":{}}', b'{"trades":{}}'):
        try:
            read(decode(body), OPEN)
        except ValueError:
            continue
        raise ValueError("invalid envelope")

    def at(event, seen, expected):
        row = one(sample(event=event), expected, seen)
        require(row["source_utc"] == stamp(event) and row["age_ms"] == (seen-event)//1_000_000, "clock")

    for delta, status in ((-1, "future"), (90*NS, RECENT), (90*NS+1, "old"), (120*NS, "old")):
        at(OPEN, OPEN+delta, status)
    # Independent UTC constants span the two DST changes, plus the study date.
    opens = ("2026-03-06T14:30:00", "2026-03-09T13:30:00", "2026-10-30T13:30:00",
             "2026-11-02T14:30:00", "2026-12-30T14:30:00")
    for day in opens:
        start = tick(day)
        end = start + 23_400*NS
        for event, seen, expected in ((start-1, start, OUTSIDE), (start, start, RECENT),
                                      (end-1, end-1, RECENT), (end-1, end, OUTSIDE), (end, end, OUTSIDE)):
            at(event, seen, expected)
    for day in ("2006-12-29", "2026-03-07", "2026-03-08", "2026-10-31", "2026-11-01"):
        t = tick(day+"T16:00:00")
        at(t, t, OUTSIDE)
    # This is a time-of-day rule. Neither an exchange calendar nor a study-date lock exists.
    for label in ("2026-12-25T16:00:00", "2026-11-27T18:00:01", "2026-12-29T14:30:00"):
        t = tick(label)
        at(t, t, RECENT)
    return dict(adapter_sha256=PIN, requested=21, full_recent=18, held=3, empty_missing=21,
                partial_missing=18, partial_invalid=2, partial_recent=1, wrong_tape_blocked=21,
                absent_tape_blocked=21, session_boundaries=len(opens)*5, invalid_envelopes=5,
                single_cases=single.total(), single_statuses=dict(single), holiday_recent=1,
                after_early_close_recent=1, prior_date_at_own_receipt_recent=1,
                snapshot_only=True, orders=0, market_observations=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
