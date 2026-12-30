"""PIP-394. One-way review of an already closed synthetic reference queue."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

P = runpy.run_path(str(Path(__file__).resolve().with_name("predicates.py")))
USDC, SOL = P["USDC"], P["SOL"]
Hold = P["Hold"]
OLD, STRICT = P["tests"]("before"), P["tests"]("strict")
ROLES = ("A", "B", "C")
HEADER = {"batch","candidates","events"}
PAIR = {"id","mint","pool","principal","tokens","back","buy","sale","complete"}
EVENT = {"seq","candidate","phase","start_ms","end_ms","code","src","dst","raw","slip_bps","body"}
ERRORS = (Hold, KeyError, IndexError, ValueError, TypeError, AttributeError, ArithmeticError, RecursionError)


def seal(trace):
    """Pin an invented reference independently before review. Never authenticates its author."""
    def raw(x):
        if type(x) is not bytes:
            raise ValueError("invalid field")
        return {"byte_count":len(x), "sha256":sha256(x).hexdigest()}
    try:
        wire = json.dumps(trace, default=raw, sort_keys=True, separators=(",",":"), allow_nan=False)
    except ERRORS:
        return None
    return sha256(b"PIP394/closed-reference/1\0"+wire.encode("ascii")).hexdigest()


def assert_ok(condition, message):
    if not condition:
        raise Hold(message)


def valid(n):
    return type(n) is int and 0 < n < 2**64


def layout(trace):
    assert_ok(type(trace) is dict and set(trace) == HEADER, "shape")
    assert_ok(type(trace["batch"]) is str and 0 < len(trace["batch"]) <= 64, "batch")
    candidates, events = trace["candidates"], trace["events"]
    assert_ok(type(candidates) is list and 1 <= len(candidates) <= 3, "batch")
    assert_ok(type(events) is list and len(events) <= 2*len(candidates)+1, "count")
    assert_ok(all(type(c) is dict for c in candidates), "identity")
    ids = Counter(c["id"] for c in candidates if c.get("id") in ROLES)
    names = Counter(v for c in candidates for v in (c.get("mint"), c.get("pool")) if type(v) is str)
    retry = 0
    prior = None
    for i, e in enumerate(events):
        assert_ok(type(e) is dict and type(e.get("seq")) is int and e["seq"] == i, "sequence")
        retry += e.get("phase") in ("buy_retry","sale_retry")
        assert_ok(retry <= 1, "count")
        start = e["start_ms"]
        assert_ok(type(start) is int and 0 <= start < 20000, "clock")
        if prior is not None:
            assert_ok(start >= prior["start_ms"] + 2100, "pace")
            assert_ok(type(prior["end_ms"]) is int and prior["start_ms"] <= prior["end_ms"] <= start, "overlap")
        prior = e
    return ids, names


def pair(candidate, events, ids, names):
    who = candidate["id"]
    assert_ok(ids[who] == 1 and set(candidate) == PAIR, "identity")
    mint, pool = candidate["mint"], candidate["pool"]
    for field in (mint, pool):
        assert_ok(P["address"](field) and field not in (USDC, SOL) and names[field] == 1, "identity")
    assert_ok(candidate["complete"] is True, "not completed originally")
    assert_ok(all(valid(candidate[k]) for k in ("principal","tokens","back")), "amount")
    assert_ok(candidate["principal"] == 500000, "scope")
    assert_ok(all(type(candidate[k]) is int for k in ("buy","sale")), "pointer")
    buy, sale = candidate["buy"], candidate["sale"]
    indexes = [i for i,e in enumerate(events) if e.get("candidate") == who]
    phases = tuple(events[i]["phase"] for i in indexes)
    assert_ok(phases in (("buy","sale"), ("buy","buy_retry","sale"), ("buy","sale","sale_retry")), "legs")
    assert_ok(indexes == list(range(indexes[0], indexes[-1]+1)), "interleaved")
    assert_ok(sale == indexes[-1] and buy == indexes[int("buy_retry" in phases)], "pointer")
    # No retry-after header is retained. A later launch cannot be confirmed after a host block.
    assert_ok(not any(e.get("code") in (429,401,403,451) for e in events[:buy]), "host block")
    for i in indexes:
        e = events[i]
        assert_ok(set(e) == EVENT, "incomplete event")
        begin, end = e["start_ms"], e["end_ms"]
        assert_ok(type(end) is int and begin <= end < min(20000, begin+4500), "timeout")
        assert_ok(type(e["code"]) is int and e["code"] == 200 and type(e["body"]) is bytes, "missing")
        expected = (USDC, mint, candidate["principal"]) if i <= buy else (mint, USDC, candidate["tokens"])
        assert_ok(valid(e["raw"]) and (e["src"],e["dst"],e["raw"]) == expected, "binding")
        assert_ok(type(e["slip_bps"]) is int and e["slip_bps"] == 74, "binding")
    assert_ok(events[sale]["end_ms"] - events[buy]["start_ms"] <= 12000, "pair expired")
    obj = SimpleNamespace(mint=mint, pair=pool, dex_id="pumpswap", quote_mint=SOL)
    if len(indexes) == 3:
        # Stop on a malformed predecessor. Never request a different route.
        skipped, = [i for i in indexes if i not in (buy, sale)]
        earliest = max(events[skipped]["end_ms"], events[skipped]["start_ms"] + 2100)
        assert_ok(earliest + (9000 if skipped < buy else 4500) <= 20000, "retry outside budget")
        if skipped > buy:
            assert_ok(earliest - events[buy]["start_ms"] <= 7500, "late sale retry")
        for fn in (OLD, STRICT):
            fn(obj, events[skipped], {}, discarded=True)
    for fn in (OLD, STRICT):
        labels = {}
        lot = fn(obj, events[buy], labels)
        assert_ok(lot == candidate["tokens"], "wrong minimum lot")
        minimum = fn(obj, events[sale], labels)
        assert_ok(minimum == candidate["back"], "wrong return")
    return candidate["tokens"], candidate["back"]


def review(trace, pin):
    """Return a separate label and unchanged synthetic minima. No price is ever added."""
    out = dict(kept=[], held={}, unidentified=0, minima={}, calls=0, delay_ms=0, live_authority=False)
    try:
        assert_ok(type(pin) is str and pin == seal(trace), "unbound")
        ids, names = layout(trace)
    except ERRORS:
        out["scope"] = "unbound or ambiguous batch"
        return out
    for c in trace["candidates"]:
        who = c.get("id")
        if who not in ROLES:
            out["unidentified"] += 1
            continue
        try:
            lot, back = pair(c, trace["events"], ids, names)
        except ERRORS:
            out["held"][who] = "unconfirmed" if c.get("complete") is not True else "inconsistent or missing"
        else:
            out["kept"].append(who)
            out["minima"][who] = {"token_units":str(lot), "micro_usdc":str(back)}
    return out
