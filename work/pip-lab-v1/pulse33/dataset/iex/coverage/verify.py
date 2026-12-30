"""Synthetic checks of frozen, isolated quote parser declarations only."""
import ast
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIRST = "9ee2545343c9194822de72671352f8f2add4e9484e95761eac14de33737fe702"
ISOLATED = "a63a6afd672d7b55a21a8bf403a9193d2ec2f39abcbae9d132572b135397bf50"
NS = 1_000_000_000
OPEN = int(datetime(2026, 12, 30, 14, 30, tzinfo=UTC).timestamp()) * NS
END = OPEN + 23_400 * NS
AGE = 90 * NS
PRIMARY = dict.fromkeys("AAPL ABAT ALMU AMD AMST AMZN GOOG GOOGL LGHL MSFT NVDA ONCY QNME RAVE TSEM TULP".split(), "XNAS")
PRIMARY.update(TEVA="XNYS", SPY="ARCX", VNQ="ARCX")
TAPES = {"XNAS": "C", "XNYS": "A", "ARCX": "B"}
RECENT = "recent IEX"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def parser():
    frozen = (HERE.parent / "First.txt").read_bytes()
    fragment = (HERE / "Original.py").read_bytes()
    require(sha256(frozen).hexdigest() == FIRST and sha256(fragment).hexdigest() == ISOLATED, "source drift")
    roots = {ast.dump(n) for n in ast.parse(frozen).body}
    declarations = ast.parse(fragment).body[1:]
    require(all(ast.dump(n) in roots for n in declarations), "unmatched declaration")
    scope = {}
    exec(compile(fragment, "isolated-quote-parser", "exec"), scope)
    require(scope["PRIMARY"] == PRIMARY and scope["MAX_AGE"] == AGE, "membership or freshness")
    return scope


def stamp(tick):
    seconds, frac = divmod(tick, NS)
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{frac:09d}Z"


def sample(symbol="AAPL", when=OPEN):
    return {"S": symbol, "t": stamp(when), "ax": "V", "bx": "V", "ap": 2, "bp": 1,
            "as": 1, "bs": 1, "z": TAPES[PRIMARY[symbol]], "c": ["R"]}


def clock_valid(event, receipt, evaluation):
    return OPEN <= event <= receipt <= evaluation < END and evaluation-event <= AGE


def check():
    scope = parser()
    read, decode = scope["parse_quotes"], scope["decode"]
    counts = {}

    def packet(parts, receipt=OPEN):
        out = read({"quotes": parts}, receipt)
        rows = {r["symbol"]: r for r in out["rows"]}
        require(sorted(rows) == sorted(PRIMARY) and len(out["rows"]) == out["requested"] == 19
                and out["received"] == len(parts) and out["observed_utc"] == stamp(receipt)
                and out["recent"] == sum(r["status"] == RECENT for r in rows.values())
                and out["research_only"] is True and out["orders"] == 0, "packet totals")
        for s, row in rows.items():
            require(row["eligible"] is False and row["country"] == "US" and row["currency"] == "USD"
                    and row["primary"] == PRIMARY[s] and row["venue"] == "IEX"
                    and ((s not in parts) == (row["status"] == "missing"))
                    and (row["status"] == RECENT or not {"bid", "ask"}.intersection(row)), "coverage")
        return rows

    def one(part, expected, receipt=OPEN, symbol="AAPL"):
        row = packet({symbol: part}, receipt)[symbol]
        require(row["status"] == expected, expected)
        counts[expected] = counts.get(expected, 0) + 1
        return row

    # A tape alone cannot replace both quoting venues. A contradictory tape
    # nevertheless passed the first version when both side codes were present.
    a = sample()
    one({k: v for k, v in a.items() if k not in ("ax", "bx")}, "venue")
    first = json.loads((HERE/"First.json").read_bytes())
    bad = dict(a, z="A")
    result = one(bad, RECENT)
    require(first["adapter_sha256"] == FIRST and first["requested_symbol"] == first["returned_symbol"] == bad["S"]
            and first["price_event_utc"] == first["received_utc"] == first["evaluated_utc"] == stamp(OPEN)
            and first["bid_venue"] == bad["bx"] and first["ask_venue"] == bad["ax"]
            and first["primary"] == result["primary"] and first["condition"] == bad["c"]
            and first["reported_tape"] == bad["z"] != first["expected_tape"] == a["z"]
            and first["adapter_status"] == result["status"] and first["eligible"] is False, "first counterexample")
    for key in ("ax", "bx"):
        for value in (None, "Q", "C", ""):
            one(dict(a, **{key: value}), "venue")
    for key, value in (("S", "MSFT"), ("symbol", "NVDA"), ("currency", "EUR"),
                       ("feed", "sip"), ("country", "CA"), ("S", "aapl")):
        one(dict(a, **{key: value}), "identity")
    for condition in ([], None, "R", ["H"], ["R", None], ["R", "X"]):
        one(dict(a, c=condition), "condition unverified")
    for condition in (["@"], ["R", "@"], ["R", "R"]):
        one(dict(a, c=condition), RECENT)
    for change in (dict(primary="XNYS"), dict(z=None), dict(z="X")):
        one(dict(a, **change), RECENT)
    one({k: v for k, v in a.items() if k != "z"}, RECENT)
    for change in (dict(bp=0), dict(ap=1), dict(bp=3), dict(bs=True), {"as": 0}):
        one(dict(a, **change), "price or depth")

    # Identity and omission at the complete requested universe.
    good = {s: sample(s) for s in PRIMARY}
    require(all(r["status"] == RECENT for r in packet(good).values()), "full quote packet")
    tape_swaps = {s: dict(q, z="B" if q["z"] != "B" else "C") for s, q in good.items()}
    require(all(r["status"] == RECENT for r in packet(tape_swaps).values()), "swapped tapes changed")
    require(all(r["status"] == "missing" for r in packet({}).values()), "empty response")
    partial = packet({"AAPL": a, "MSFT": None, "NVDA": dict(sample("NVDA"), bx="Q")})
    require([partial[s]["status"] for s in ("AAPL", "MSFT", "NVDA")] == [RECENT, "identity", "venue"]
            and sum(r["status"] == "missing" for r in partial.values()) == 16, "partial response")
    for body in (b'{"quotes":{"AAPL":{},"AAPL":{}}}', b'{"quotes":{"AAPL":{"t":1,"t":2}}}',
                 b'{"quotes":{"aapl":{}}}', b'{"feed":"sip","quotes":{}}', b'{"trades":{}}'):
        try:
            read(decode(body), OPEN)
        except ValueError:
            continue
        raise ValueError("ambiguous envelope")

    for value in (None, "2026-12-30", "2026-12-30T14:30:00", "2026-12-30T14:30:00.0000000001Z",
                  "2026-12-30T09:30:00-05:00", "2026-02-29T14:30:00Z"):
        one(dict(a, t=value), "time")
    for event, seen, expected in ((OPEN, OPEN, RECENT), (OPEN+1, OPEN, "future"),
                                  (OPEN, OPEN+AGE, RECENT), (OPEN, OPEN+AGE+1, "old"),
                                  (OPEN, OPEN+120*NS, "old"), (END-1, END-1, RECENT)):
        row = one(sample(when=event), expected, seen)
        require(row["source_utc"] == stamp(event) and row["age_ms"] == (seen-event)//1_000_000
                and clock_valid(event, seen, seen) == (expected == RECENT), "nanosecond comparison")
    outside = ((OPEN-1, OPEN), (END-1, END), (END, END), (OPEN-86400*NS, OPEN-86400*NS))
    for event, seen in outside:
        one(sample(when=event), RECENT, seen)
        require(not clock_valid(event, seen, seen), "session gap")
    fixed = one(a, RECENT, OPEN+NS)
    require(clock_valid(OPEN, OPEN+NS, OPEN+AGE) and not clock_valid(OPEN, OPEN+NS, OPEN+AGE+1)
            and not clock_valid(OPEN, OPEN+NS, OPEN+NS-1) and fixed["age_ms"] == 1000, "later assessment")
    return dict(adapter_sha256=FIRST, synthetic=True, requested=19, empty_missing=19,
                partial_missing=16, partial_invalid=2, partial_recent=1, tape_conflicts_accepted=19,
                outside_session_recent=4, rejected_envelopes=5, one_row_checks=sum(counts.values()),
                single_statuses=counts, evaluation_recheck=False, trade_outputs=0, orders=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
