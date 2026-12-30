"""PIP-608 independent, opening-only issuer decision. Standard library, no I/O."""
from datetime import datetime
from fractions import Fraction
import re


CORE = frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
PANEL = CORE | {"TEVA", "VNQ", "SPY"}
NS = 10**9
STAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?Z")
TICKER = re.compile(r"[A-Z0-9.:-]{1,18}")
PRICE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def _require(condition):
    if not condition:
        raise ValueError("insufficient opening evidence")


def _ns(value):
    match = STAMP.fullmatch(value) if type(value) is str else None
    _require(match is not None)
    seconds = datetime.fromisoformat(match[1]) - datetime(1970, 1, 1)
    return (seconds.days*86400 + seconds.seconds)*NS + int((match[2] or "").ljust(9, "0"))


CUTOFF = _ns("2026-12-31T09:00:00Z")
OPEN = _ns("2026-12-31T15:00:00Z")
END = _ns("2026-12-31T15:03:00Z")


def _issuer(symbol):
    return "GOOG" if symbol == "GOOGL" else symbol


def _metadata(page, receipt):
    _require(type(page) is dict and page.keys() == {"news", "more"} and page["more"] is False)
    records = page["news"]
    _require(type(records) is list and len(records) < 50)
    origins, revisions, mentioned = {}, {}, set()
    for record in records:
        _require(type(record) is dict and record.keys() ==
                 {"id", "created_at", "updated_at", "source", "symbols"})
        identifier, source, labels = record["id"], record["source"], record["symbols"]
        _require(type(identifier) is int and 0 < identifier < 2**63)
        _require(type(source) is str and source in ("fiscal.ai", "benzinga"))
        _require(type(labels) is list and 1 <= len(labels) <= 256)
        _require(all(type(s) is str and TICKER.fullmatch(s) for s in labels))
        tags = frozenset(labels)
        created, updated = _ns(record["created_at"]), _ns(record["updated_at"])
        _require(0 < created <= updated <= receipt)
        _require(origins.setdefault(identifier, (created, source)) == (created, source))
        versions = revisions.setdefault(identifier, {})
        _require(versions.setdefault(updated, tags) == tags)
        # Record exclusions before collapsing revisions, including multi-issuer tags.
        if updated >= CUTOFF:
            mentioned.update(_issuer(s) for s in tags & CORE)
    events = []
    for key, (created, _) in origins.items():
        if created < CUTOFF:
            continue
        latest = max(revisions[key])
        labels = revisions[key][latest]
        if labels <= CORE and len({_issuer(s) for s in labels}) == 1:
            events.append((created, latest, labels))
    return events, mentioned


def _amount(value):
    _require(type(value) is str and len(value) <= 128 and PRICE.fullmatch(value))
    return Fraction(value)


def _prices(prices, receipt):
    _require(type(prices) is dict and prices.keys() <= PANEL)
    gaps = {}
    for symbol in prices.keys() & CORE:
        row = prices[symbol]
        _require(type(row) is dict and row.keys() == {"bid", "ask", "source_utc"})
        bid, ask = _amount(row["bid"]), _amount(row["ask"])
        _require(0 < bid <= ask)
        gap = 2*(ask-bid)/(ask+bid)
        _require(gap <= Fraction(25, 10000))
        updated = _ns(row["source_utc"])
        # The quote receipt must follow news receipt and precede END. This bound
        # can only rule out impossible source times. Caller still checks actual age.
        _require(receipt-5*NS <= updated < END)
        gaps[symbol] = (gap, updated)
    return gaps


def choose(news_page, prices, seen_utc, universe):
    """Return (tagged_symbol, control_symbol) or None, without mutating inputs.

    seen_utc is the news receipt. Prices are the already eligible opening quotes
    only. The caller owns quote-receipt timing, age, sizes, tape and conditions.
    Never run this function again with later prices to replace a selected name.
    """
    try:
        _require(type(universe) in (set, frozenset) and universe == CORE)
        receipt = _ns(seen_utc)
        _require(OPEN <= receipt < END)
        events, mentioned = _metadata(news_page, receipt)
        quotes = _prices(prices, receipt)
    except (ValueError, TypeError, KeyError, ArithmeticError):
        return None
    ranked = [(-publication, quotes[s][0], s)
              for publication, revision, names in events
              for s in names & quotes.keys() if quotes[s][1] >= revision]
    if not ranked:
        return None
    _, gap, candidate = min(ranked)
    controls = [(abs(other-gap), s) for s, (other, _) in quotes.items()
                if _issuer(s) != _issuer(candidate) and _issuer(s) not in mentioned]
    return (candidate, min(controls)[1]) if controls else None
