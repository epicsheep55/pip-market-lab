"""Offline status projection from normalized, independently reviewed study summaries.

No file, network, time or trading interfaces. Neither a source reader nor an
authenticator. Never use caller-supplied flags as evidence for a real study.
"""
from datetime import datetime
from fractions import Fraction
import re


DAY = "2026-12-31"
PRIOR = "2026-12-30"
SEC = 1_000_000_000
FIXED = frozenset("AAPL AMZN GOOGL NVDA".split())
UNIVERSE = frozenset(
    "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
)


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _ns(text):
    match = type(text) is str and re.fullmatch(
        r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?Z", text)
    _need(match, "expected UTC timestamp ending in Z")
    time = datetime.fromisoformat(match[1])
    seconds = (time.toordinal()*24 + time.hour)*3600 + time.minute*60 + time.second
    return seconds*SEC + int((match[2] or "").ljust(9, "0"))


def _at(clock):
    return _ns(f"{DAY}T{clock}:00Z")


WINDOWS = {key: (_at(begin), _at(end)) for key, begin, end in (
    ("early", "08:00", "08:30"), ("late", "15:36", "15:52"),
    ("opening", "15:00", "15:03"), ("later", "20:00", "20:03"))}


def _count(v):
    return type(v) is int and v >= 0


def _tw_ns(text):
    ns = _ns(text)
    _need("." not in text or len(text.split(".")[1]) <= 7, "Taiwan stamp exceeds microseconds")
    return ns


def _receipt(row, key, now, extra):
    fields = {"slot", "requested", "received", "replayed"} | extra
    _need(type(row) is dict and set(row) == fields, "incomplete or unexpected summary")
    _need(row["slot"] == key and row["replayed"] is True, "unverified or wrong slot")
    start, stop = WINDOWS[key]
    tw = key in ("early", "late")
    parse = _tw_ns if tw else _ns
    req, seen = parse(row["requested"]), parse(row["received"])
    _need(start <= req <= seen < stop and seen <= now, "out of sequence or outside window")
    # US checked <= requested, provider <= checked + 30s, seen <= provider + 30s.
    # The two individual comparisons still belong to full replay.
    _need(seen - req <= (26 if tw else 60)*SEC, "request exceeds study timing bounds")
    return seen


def _result(status, reason, **details):
    return dict(status=status, reason=reason, qualifying_sales=0, orders=0,
                execution_allowed=False, milestone_credit=0, **details)


def _taiwan_file(row, key, now):
    seen = _receipt(row, key, now, {"http_status", "date", "server", "rows", "supported",
                                  "basket", "reference"})
    _need(type(row["http_status"]) is int and row["http_status"] == 200, "unsuccessful response")
    n, s = row["rows"], row["supported"]
    _need(_count(n) and _count(s) and 0 < s <= n, "no supported observations or inconsistent counts")
    _need(row["date"] in (PRIOR, DAY), "wrong trading day")
    if row["server"] is not None:
        server = _tw_ns(row["server"])
        # Midnight on the stated trading date in Taipei is 16:00 UTC the prior day.
        _need(_ns(row["date"]+"T00:00:00Z")-8*3600*SEC <= server <= seen+60*SEC,
              "server stamp inconsistent with trading date or receipt")
        if row["date"] == DAY:
            _need(server >= _at("06:30"), "server date before cutoff")
    b, r = row["basket"], row["reference"]
    if row["date"] == PRIOR:
        _need(b is None and r is None, "prior file cannot count toward target")
        return False
    # The ten are included in the reference. There are only 1,065 other names.
    _need(_count(b) and _count(r) and b <= 10 and b <= r <= min(s, 1065+b),
          "impossible overlap or coverage")
    return True


def taiwan(as_of, first=None, second=None):
    """Project PIP-594. A prior-day receipt never earns a target close."""
    now = _ns(as_of)
    slots = {"early": "pending", "late": "conditional"}
    info = dict(slots=slots, target_files=0, basket=None, reference=None,
                basket_complete=False, comparison_complete=False, verified_pairs=0)
    for key, row in (("early", first), ("late", second)):
        if row is None:
            if key == "early" and second is not None:
                slots.update(early="missing", late="rejected")
                return _result("failed", "orphan late observation", **info)
            if now < WINDOWS[key][1]:
                slots[key] = "pending"
                return _result("pending", f"awaiting {key} observation", **info)
            slots[key] = "missed"
            if key == "early":
                slots["late"] = "blocked"
            return _result("failed", f"missed {key} observation", **info)
        try:
            target = _taiwan_file(row, key, now)
        except ValueError as error:
            slots[key] = "failed"
            if key == "early":
                slots["late"] = "blocked" if second is None else "rejected"
            return _result("failed", str(error), **info)
        if not target:
            slots[key] = "prior_day_only"
            if key == "late":
                return _result("failed", "neither file supplies the target day", **info)
            continue
        slots[key] = "observed"
        if key == "early":
            slots["late"] = "skipped" if second is None else "rejected"
        info.update(target_files=1, basket=row["basket"], reference=row["reference"],
                    basket_complete=row["basket"] == 10, comparison_complete=row["reference"] == 1075)
        if slots["late"] == "rejected":
            return _result("failed", "extra observation after target file", **info)
        if not info["comparison_complete"]:
            return _result("unpriced", "incomplete original mark coverage", **info)
        return _result("observed", "complete descriptive marks only", **info)


def _price(text):
    _need(type(text) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,10})?", text),
          "invalid price format")
    value = Fraction(text)
    _need(Fraction(1, 1_000_000) <= value <= 10_000_000, "price outside source bounds")
    return value


def _opening(row, now):
    seen = _receipt(row, "opening", now, {"sealed", "seal_id", "pair", "asks"})
    _need(seen <= _ns(row["sealed"]) <= now and _ns(row["sealed"]) < WINDOWS["later"][0],
          "missing or late selection lock")
    _need(type(row["seal_id"]) is str and re.fullmatch("[0-9a-f]{64}", row["seal_id"]),
          "invalid opening identifier")
    pair = row["pair"]
    if pair is not None:
        _need(type(pair) is list and len(pair) == 2 and
              all(type(symbol) is str and symbol in UNIVERSE for symbol in pair),
              "invalid pair")
        _need(len({"Alphabet" if symbol in ("GOOG", "GOOGL") else symbol for symbol in pair}) == 2,
              "same issuer")
    asks = row["asks"]
    _need(type(asks) is dict and set(asks) == FIXED.union(pair or []), "changed roster")
    locked = {}
    for symbol, ask in asks.items():
        if ask is None:
            _need(symbol not in (pair or []), "selected name lacks an eligible ask")
            continue
        _need(type(ask) is list and len(ask) == 3, "invalid opening terms")
        price, units, n = ask
        _need(_count(units) and 0 < units <= 1_000_000_000 and _count(n), "invalid opening units")
        ask_price = _price(price)
        _need(ask_price > Fraction(1, 1_000_000), "no legal lower bid at opening")
        expected = min(units, Fraction(3999) // (ask_price * Fraction(501, 500)))
        _need(n == expected, "quantity differs from original stressed sizing")
        if n:
            locked[symbol] = n
    return seen, locked


def _later(row, now, opening, start, locked):
    seen = _receipt(row, "later", now, {"opening_id", "bids", "cost_bps"})
    _need(row["opening_id"] == opening["seal_id"], "opening link changed")
    _need(297*60*SEC <= seen-start <= 303*60*SEC, "receipt gap")
    costs = row["cost_bps"]
    _need(type(costs) is list and all(_count(c) for c in costs) and sorted(costs) == [0, 5, 20],
          "incomplete cost review")
    bids = row["bids"]
    _need(type(bids) is dict and set(bids) <= locked.keys(), "unlocked or substitute name")
    priced = set()
    for symbol, quote in bids.items():
        if quote is None:
            continue
        _need(type(quote) is list and len(quote) == 2, "invalid closing terms")
        _need(_price(quote[0]) < 10_000_000, "no legal higher ask at closing")
        _need(_count(quote[1]) and 0 < quote[1] <= 1_000_000_000, "invalid closing units")
        if quote[1] >= locked[symbol]:
            priced.add(symbol)
    return priced


def us(as_of, opening=None, later=None):
    """Project PIP-608. Track one distinct locked quantity per original ticker."""
    now = _ns(as_of)
    slots = {"opening": "pending", "later": "conditional"}
    info = dict(slots=slots, observed_readings=0, locked=[], no_entry=[], priced=[],
                unpriced=[], fixed_priced=0, news_pair=False, pair_priced=False)
    if opening is None:
        if later is not None:
            slots.update(opening="missing", later="rejected")
            return _result("failed", "orphan later observation", **info)
        if now < WINDOWS["opening"][1]:
            return _result("pending", "awaiting opening", **info)
        slots.update(opening="missed", later="blocked")
        return _result("failed", "missed opening", **info)
    try:
        start, locked = _opening(opening, now)
    except ValueError as error:
        slots.update(opening="failed", later="blocked" if later is None else "rejected")
        return _result("failed", str(error), **info)
    slots["opening"] = "observed"
    pair = opening["pair"]
    info.update(observed_readings=1, locked=sorted(locked), news_pair=bool(pair),
                no_entry=sorted(opening["asks"].keys()-locked.keys()))
    if not locked:
        if later is not None:
            slots["later"] = "rejected"
            return _result("failed", "later observation without locked units", **info)
        slots["later"] = "skipped"
        return _result("observed", "valid opening without locked units", **info)
    if later is None:
        if now < WINDOWS["later"][1]:
            slots["later"] = "pending"
            return _result("pending", "awaiting later observation", **info)
        slots["later"] = "missed"
        info["unpriced"] = sorted(locked)
        return _result("unpriced", "missed exit for locked units", **info)
    try:
        priced = _later(later, now, opening, start, locked)
    except ValueError as error:
        slots["later"] = "failed"
        info["unpriced"] = sorted(locked)
        return _result("unpriced", str(error), **info)
    slots["later"] = "observed"
    info.update(observed_readings=2, priced=sorted(priced), unpriced=sorted(locked.keys()-priced),
                fixed_priced=len(FIXED & priced), pair_priced=bool(pair) and set(pair) <= priced)
    if info["unpriced"]:
        return _result("unpriced", "missing or insufficient bid for locked units", **info)
    return _result("observed", "all locked illustrations priced", **info)
