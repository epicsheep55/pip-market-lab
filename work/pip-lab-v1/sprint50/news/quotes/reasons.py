"""Offline explanations for already checked PIP-608 records. No I/O or clock access."""
from collections import Counter
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
import re

FIXED = ("AAPL", "AMZN", "GOOGL", "NVDA")
EXCLUDED = {"TEVA": ("XNYS", "A"), "SPY": ("ARCX", "B"), "VNQ": ("ARCX", "B")}
PANEL = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE SPY TEVA TSEM TULP VNQ".split()
SEC = 10**9
PASS = "research price"


def need(valid, reason):
    if not valid:
        raise ValueError(reason)


def ns(t):
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(?:Z|\+00:00)", t)
    need(m, "UTC receipt")
    whole = datetime.fromisoformat(m[1] + "+00:00")
    return int(whole.timestamp()) * SEC + int((m[2] or "").ljust(9, "0"))


def price(x):
    if type(x) not in (float, int, Decimal):
        return None
    d = Decimal(str(x))
    if d.is_finite() and Decimal(".000001") <= d <= 10**7 and d.as_tuple().exponent >= -10:
        return Fraction(d)
    return None


def units(n):
    return type(n) is int and 0 < n <= 10**9


def reason(s, quotes, seen):
    """Reconstruct first failure and any simultaneous problems on saved US panels."""
    q = quotes.get(s)
    row = dict(symbol=s, status=PASS, blockers=[], age_ns=None, spread_bps_ratio=None)
    bad = row["blockers"]
    if s not in quotes:
        bad.append("missing")
    elif type(q) is not dict:
        bad.append("identity")
    else:
        primary, tape = EXCLUDED.get(s, ("XNAS", "C"))
        identity = dict(S=s, symbol=s, currency="USD", feed="iex", country="US")
        if any(q.get(k, v) != v for k, v in identity.items()):
            bad.append("identity")
        if (q.get("primary", primary), q.get("z"), q.get("venue", "IEX")) != (primary, tape, "IEX"):
            bad.append("listing or tape")
        if (q.get("ax"), q.get("bx")) != ("V", "V"):
            bad.append("venue")
        try:
            source = ns(q.get("t"))
            lag = row["age_ns"] = seen - source
        except (TypeError, ValueError, OverflowError, OSError):
            bad.append("time")
            lag = None
        if lag is not None and not 0 <= lag <= 90 * SEC:
            bad.append("future" if lag < 0 else "old")
        if s in EXCLUDED:
            bad.append("instrument under review")
        # Receipts here are limited to the two frozen December US studies.
        if lag is not None and not all(52200 <= (x // SEC) % 86400 < 75600 for x in (source, seen)):
            bad.append("outside regular clock")
        bid, ask = price(q.get("bp")), price(q.get("ap"))
        valid = bid is not None and ask is not None and bid < ask
        if not valid or not all(units(q.get(k)) for k in ("bs", "as")):
            bad.append("price or depth")
        if q.get("c") != ["R"]:
            bad.append("condition unverified")
        if lag is not None and 5 * SEC < lag <= 90 * SEC:
            bad.append("over 5 seconds")
        if valid:
            gap = 20000 * (ask - bid) / (ask + bid)
            row["spread_bps_ratio"] = [gap.numerator, gap.denominator]
            if gap > 25:
                bad.append("over 25 bp")
    if bad:
        row["status"] = bad[0]
    else:
        row.update(ask=str(q["ap"]), bid=str(q["bp"]), ask_units=q["as"], bid_units=q["bs"])
    return row


def check_panel(src, panel):
    """Use the same quote gates for the archived controls and fictional examples."""
    seen = ns(src["seen"])
    need(src["seen"][:10] in ("2026-12-30", "2026-12-31"), "outside saved study dates")
    need(src["open"] is panel["open"] is True and src["research_only"] is panel["research_only"] is True,
         "not an open research panel")
    need(src["feed"] == "iex" and panel["feed"] == "IEX" and src["currency"] == "USD", "feed or currency")
    need(type(src["orders"]) is type(panel["orders"]) is int and src["orders"] == panel["orders"] == 0
         and panel["trade_candidates"] == [], "research scope")
    req = [ns(src[k]) for k in ("started", "checked", "requested", "seen")]
    provider = ns(src["provider"])
    need(req == sorted(req) and abs(provider - req[1]) <= 30 * SEC and 0 <= seen - provider <= 30 * SEC,
         "receipt chronology")
    need(ns(panel["seen_utc"]) == seen and ns(panel["market_clock_utc"]) == provider, "receipt mismatch")
    quotes = src["quote_page"]["quotes"]
    saved = panel["rows"]
    need(src["symbols"] == PANEL and set(quotes) <= set(PANEL) and [r["symbol"] for r in saved] == PANEL,
         "symbol order, duplication or omission")
    need(panel["requested"] == len(PANEL) and panel["received"] == len(quotes), "panel size")
    rows = {}
    for stored in saved:
        s = stored["symbol"]
        r = rows[s] = reason(s, quotes, seen)
        need(stored["status"] == r["status"], f"{s} first reason")
        if r["status"] == PASS:
            need(ns(stored["source_utc"]) == ns(quotes[s]["t"]) and r["age_ns"] // 10**6 == stored["age_ms"]
                 and all(Fraction(stored[k]) == Fraction(r[k]) for k in ("bid", "ask")), f"{s} quote")
    need(sum(r["status"] == PASS for r in rows.values()) == panel["research_prices"], "price count")
    return rows


def position(s, opening, saved, later, phase):
    """First unavailable step wins. Never use a replacement or an invalid bid."""
    n = saved["size"]
    need(type(n) is int and n >= 0, f"{s} integer quantity")
    if opening["status"] != PASS:
        need(saved == {"size": 0, "status": "no price"}, f"{s} no price")
        return dict(size=0, status="no_entry", reason=opening["status"])
    ask = Fraction(opening["ask"])
    available = opening["ask_units"]
    # Prove maximality via the next whole share instead of recomputing a floor.
    fits = lambda k: k * ask.numerator * 501 <= 3999 * 500 * ask.denominator
    need(units(saved["available"]) and saved["available"] == available and Fraction(saved["ask"]) == ask
         and n <= available and fits(n) and (n == available or not fits(n + 1)), f"{s} original size")
    need(saved["status"] == ("locked" if n else "under one share"), f"{s} opening status")
    if not n:
        return dict(status="no_entry", reason="under one share", size=0)
    row = dict(size=n, opening_limit="ask units" if n == available else "budget",
               bid_units=None, shortage=None, surplus=None)
    if phase == "opening":
        row.update(status="pending", reason="no later decision assessed")
    elif phase == "missing":
        row.update(status="missing bid", reason="no later receipt")
    elif later["status"] != PASS:
        row.update(status="missing bid", reason=later["status"])
    else:
        capacity = later["bid_units"]
        row.update(bid_units=capacity, shortage=max(0, n - capacity), surplus=max(0, capacity - n))
        if capacity < n:
            row.update(status="insufficient bid", reason="below locked size")
        else:
            row.update(status="priced", reason="full locked size covered")
    return row


def explain(opening, first, later=None, second=None, outcome=None):
    """Accept verified source + checked dictionaries. A missing exit requires final outcome evidence."""
    need((later is None) == (second is None), "both parts of later receipt required")
    phase = "later" if later is not None else "missing" if outcome is not None else "opening"
    settled = phase != "opening"
    panels = {}
    for key, hour, src, checked in (("opening", "15", opening, first), ("later", "20", later, second)):
        if src is None:
            continue
        lower = ns(f"2026-12-31T{hour}:00:00Z")
        need(src["slot"] == key and lower <= ns(src["started"]) <= ns(src["seen"]) < lower + 180 * SEC,
             "slot mismatch")
        panels[key] = check_panel(src, checked["panel"])
    elapsed = None
    if later is not None:
        elapsed = ns(later["seen"]) - ns(opening["seen"])
        need(297 * 60 * SEC <= elapsed <= 303 * 60 * SEC, "interval mismatch")
        need(second["holdings"] == {} and second["selection"] is None, "second selection")
    selection = first["selection"]
    tagged, control = pair = (selection["news"], selection["control"])
    selected = selection["reason"] == "paired"
    if selected:
        issuers = {"Alphabet" if s in ("GOOG", "GOOGL") else s for s in pair}
        need(len(issuers) == 2 and all(s in PANEL and panels["opening"][s]["status"] == PASS for s in pair),
             "distinct selected issuers with opening prices")
    else:
        need(pair == (None, None), "partial assignments")
    original = first["holdings"]
    need(set(original) == set(FIXED).union(pair if selected else ()), "changed holdings")
    holdings = {}
    for s in PANEL:
        roles = [key for key, used in (("fixed", s in FIXED), ("tagged", s == tagged), ("control", s == control)) if used]
        if roles:
            holding = position(s, panels["opening"][s], original[s], panels.get("later", {}).get(s), phase)
            holdings[s] = dict(holding, roles=roles)
        for slot, panel in panels.items():
            r = panel[s]
            r["roles"] = roles
            if not roles:
                r["use"] = "unassigned" if r["status"] == PASS else "rejected"
            elif slot == "opening":
                r["use"] = "locked" if holdings[s]["size"] else "no_entry"
            else:
                r["use"] = holdings[s]["status"]
    overlap = sorted(set(pair).intersection(FIXED))
    cov = dict(phase=phase, pair_selected=selected, overlap=overlap,
               pair_priced=all(holdings[s]["status"] == "priced" for s in pair) if selected and settled else None)
    for key, names in (("fixed", FIXED), ("unique", holdings)):
        locked = sum(holdings[s]["size"] > 0 for s in names)
        priced = sum(holdings[s]["status"] == "priced" for s in names)
        cov[key + "_total"] = len(names)
        cov[key + "_locked"] = locked
        cov[key + "_priced"] = priced if settled else None
        cov[key + "_no_entry"] = len(names) - locked
        cov[key + "_unpriced"] = locked - priced if settled else None
    need(later is None or cov["unique_locked"] > 0, "nothing locked")
    if outcome is not None:
        need(outcome["fixed"] == list(FIXED) and outcome["overlap"] == overlap and outcome["elapsed_ns"] == elapsed
             and (outcome["tagged"], outcome["control"]) == pair and outcome["selection"] == selection["reason"]
             and outcome["results"].keys() == holdings.keys(), "changed assignments or timing")
        need(type(outcome["fixed_priced"]) is int and outcome["fixed_priced"] == cov["fixed_priced"]
             and (outcome["tagged_minus_control_pp"] is not None) == bool(cov["pair_priced"]), "coverage")
        for s, h in holdings.items():
            r = outcome["results"][s]
            need(type(r["size"]) is int and (r["size"], r["status"]) == (h["size"], h["status"]), f"{s} result")
            if not h["size"]:
                need(r["why"] == original[s]["status"], f"{s} entry reason")
            else:
                expected = panels["later"][s].get("bid") if later is not None else None
                need(type(r["bid_units"]) is type(h["bid_units"]) and r["bid_units"] == h["bid_units"]
                     and Fraction(r["ask"]) == Fraction(original[s]["ask"])
                     and (r["bid"] is None if expected is None else Fraction(r["bid"]) == Fraction(expected)),
                     f"{s} sale evidence")
    return dict(quotes={k: list(panels[k].values()) if k in panels else [] for k in ("opening", "later")},
                holdings=holdings, coverage=cov,
                counts={k: dict(Counter(r["status"] for r in p.values())) for k, p in panels.items()})
