"""Resolve a single inventory snapshot. No lookups, inferred prices or row selection."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
import json
import re
from urllib.parse import quote


# This is the supported subset for this snapshot. A valid-looking unknown code
# does not establish a market. Segments deliberately remain separate.
_VENUES = {
    "US": "XNAS XNCM XNMS XNGS XNYS XASE ARCX BATS".split(),
    "IL": ["XTAE"], "TW": ["XTAI", "ROCO"], "GB": ["XLON"],
    "CA": ["XTSE", "XTSX"], "JP": ["XJPX", "XTKS"], "HK": ["XHKG"],
    "FI": ["XHEL"], "SE": ["XSTO"], "NO": ["XOSL"], "DK": ["XCSE"],
    "DE": ["XETR", "XFRA"], "NL": ["XAMS"], "FR": ["XPAR"],
    "IT": ["XMIL"], "CH": ["XSWX"], "ES": ["XMAD"], "BE": ["XBRU"],
    "AU": ["XASX"], "NZ": ["XNZE"], "BR": ["BVMF"], "ZA": ["XJSE"],
    "CN": ["XSHG", "XSHE"], "IN": ["XNSE", "XBOM"], "SG": ["XSES"],
    "KR": ["XKRX", "XKOS"], "MX": ["XMEX"],
}
_ALIASES = {
    ("US", "NYSE"): "XNYS", ("US", "NEW YORK STOCK EXCHANGE"): "XNYS",
    ("US", "NASDAQ"): "XNAS", ("US", "NASDAQ STOCK MARKET"): "XNAS",
    ("US", "NYSE AMERICAN"): "XASE", ("US", "NYSE ARCA"): "ARCX",
    ("IL", "TASE"): "XTAE", ("IL", "TEL AVIV STOCK EXCHANGE"): "XTAE",
    ("TW", "TAIWAN STOCK EXCHANGE"): "XTAI", ("TW", "TWSE"): "XTAI",
    ("GB", "LONDON STOCK EXCHANGE"): "XLON", ("JP", "TOKYO STOCK EXCHANGE"): "XTKS",
    ("HK", "HONG KONG STOCK EXCHANGE"): "XHKG",
}
_MAJOR = frozenset(("USD ILS TWD EUR GBP CAD JPY HKD SEK NOK DKK CHF AUD NZD BRL "
                    "ZAR CNY INR SGD KRW MXN").split())
_KINDS = ("common", "reit", "adr", "preferred", "fund")
_FAMILY = {"XNCM": "XNAS", "XNMS": "XNAS", "XNGS": "XNAS", "XTKS": "XJPX"}


def _match(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def _label(value):
    if (type(value) is str and value.isascii() and value.isprintable()
            and 0 < len(value) <= 80):
        return " ".join(value.upper().split()) or None


def _isin(code):
    """Envelope and ISO-style check digit only. Never certifies assignment."""
    if _match(code, r"[A-Z]{2}[A-Z0-9]{9}[0-9]"):
        digits = "".join(str(int(c, 36)) for c in code)
        checksum = 0
        for i, c in enumerate(reversed(digits)):
            n = int(c) * (1 + i % 2)
            checksum += n - 9 if n >= 10 else n
        if checksum % 10 == 0:
            return "isin:" + code


def _issuer(value):
    if _match(value, r"[a-z][a-z0-9_.-]{0,31}(?::[a-zA-Z0-9_.-]{1,64}){1,4}"):
        if value.startswith("sec:") and not _match(value, r"sec:cik:[0-9]{10}"):
            return None
        if value != "sec:cik:0000000000":
            return value


def canonical(row):
    """Return a new descriptor. An unresolved local listing has a null key."""
    r = row if isinstance(row, dict) else {}
    issues = []
    source = r.get("source")
    country, venue = _label(r.get("country")), _label(r.get("venue"))
    symbol = r.get("symbol")
    scope = "exchange"
    if not _match(source, r"[a-z][a-z0-9_-]{0,63}"):
        issues.append("source")
    if country not in _VENUES:
        issues.append("country")
    if source == "us_directory" and country == "US" and venue in ("NYSE", "TXSE", "CBOE"):
        # SEC's exchange labels do not resolve a particular exchange segment.
        scope = "sec-label"
    else:
        venue = _ALIASES.get((country, venue), venue)
        if venue not in _VENUES.get(country, ()):
            issues.append("venue")
    if source == "openfigi_xtae":
        scope = "openfigi"
        if (country, venue) != ("IL", "XTAE"):
            issues.append("source_market")
    if source == "us_directory":
        expected = "sec" if scope == "sec-label" else "nasdaq"
        if (country != "US" or venue not in ("XNAS", "NYSE", "TXSE", "CBOE")
                or r.get("provider", expected) != expected):
            issues.append("source_market")
    if source == "twse" and (country, venue) != ("TW", "XTAI"):
        issues.append("source_market")
    if (type(symbol) is not str or not 0 < len(symbol) <= 128
            or not symbol.isprintable() or symbol != symbol.strip()
            or symbol.upper() in {"UNKNOWN", "N/A", "-", "NULL"}):
        issues.append("symbol")
        symbol = None
    key = None if issues else f"{country}:{scope}:{venue}:{quote(symbol, safe='')}"
    security, issuer = _isin(r.get("isin")), _issuer(r.get("issuer_id"))
    if r.get("isin") is not None and security is None:
        issues.append("isin")
    if r.get("issuer_id") is not None and issuer is None:
        issues.append("issuer_id")
    if r.get("kind") not in (*_KINDS, "other", "unknown"):
        issues.append("kind")
    if r.get("price") is not None:
        if source in ("us_directory", "openfigi_xtae"):
            issues.append("inventory_only")
        if source == "twse" and (r.get("currency") != "TWD" or r.get("price_kind") != "close"):
            issues.append("source_price")
    return dict(country=country, venue=venue, symbol=symbol, listing_id=key,
                security_id=security, issuer_id=issuer, scope=scope, issues=sorted(issues))


def _date(value):
    if _match(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}"):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass


def _price(value):
    if _match(value, r"[0-9]+(?:\.[0-9]+)?"):
        amount = Decimal(value)
        if amount > 0:
            return amount


def _signature(row):
    try:
        return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return None


def resolve(rows):
    """One descriptor per input in order. Boolean dual_listed means supported
    by this snapshot. False covers unresolved relationships as well as singletons.
    Price usability is a structural comparison check, never proof of freshness.
    """
    rows = [r if isinstance(r, dict) else {} for r in rows]
    out = [canonical(r) for r in rows]
    keys = [_signature(r) for r in rows]
    repeats = Counter(keys)
    identities = defaultdict(set)
    securities = defaultdict(set)
    labels = defaultdict(set)
    prices = defaultdict(set)
    events = []
    for r, o in zip(rows, out):
        key, security, issuer = o["listing_id"], o["security_id"], o["issuer_id"]
        if key:
            labels["symbol", o["symbol"]].add(key)
            if type(r.get("name")) is str and r["name"].strip():
                labels["name", r["name"]].add(key)
            if issuer:
                labels["issuer", issuer].add(key)
            if security:
                identities[key, "isin"].add(security)
            if issuer:
                namespace = issuer.rsplit(":", 1)[0]
                identities[key, "issuer", namespace].add(issuer)
                if security:
                    securities[security, "issuer", namespace].add(issuer)
            if r.get("kind") in _KINDS:
                identities[key, "kind"].add(r["kind"])
                if security:
                    securities[security, "kind"].add(r["kind"])
            if o["scope"] == "openfigi" and _match(r.get("figi"), r"[A-Z0-9]{12}"):
                identities[key, "figi"].add(r["figi"])
        stamp, prior = _date(r.get("asof")), _date(r.get("prior_asof"))
        unit, kind = r.get("currency"), r.get("price_kind")
        now_key = old_key = None
        if (key and not o["issues"] and stamp and type(unit) is str and unit in _MAJOR
                and kind in ("close", "delayed")):
            mark = _price(r.get("price"))
            if mark is not None:
                now_key = (key, stamp, kind)
                prices[now_key].add((unit, mark))
                old = _price(r.get("prior"))
                if prior and prior < stamp and old is not None:
                    old_key = (key, prior, "close")
                    prices[old_key].add((unit, old))
        events.append((now_key, old_key))

    bad = {k[0] for k, values in identities.items() if len(values) > 1}
    inconsistent = {k[0] for k, issuers in securities.items() if len(issuers) > 1}
    bad.update(o["listing_id"] for o in out if o["security_id"] in inconsistent and o["listing_id"])
    markets = defaultdict(set)
    for o in out:
        if (o["listing_id"] and o["listing_id"] not in bad and o["security_id"]
                and not o["issues"] and o["scope"] != "sec-label"):
            markets[o["security_id"]].add((o["country"], _FAMILY.get(o["venue"], o["venue"])))
    for r, o, key, (current, prior) in zip(rows, out, keys, events):
        valid = bool(o["listing_id"] and o["listing_id"] not in bad)
        name = r.get("name")
        o["symbol_collision"] = bool(o["listing_id"] and len(labels["symbol", o["symbol"]]) > 1)
        o["name_collision"] = bool(o["listing_id"] and type(name) is str and len(labels["name", name]) > 1)
        o["issuer_multi_listing"] = bool(o["listing_id"] and o["issuer_id"]
                                          and len(labels["issuer", o["issuer_id"]]) > 1)
        o["identity_conflict"] = o["listing_id"] in bad
        o["dual_listed"] = (valid and not o["issues"] and o["scope"] != "sec-label"
                            and len(markets.get(o["security_id"], ())) > 1)
        o["duplicate"] = key is not None and repeats[key] > 1
        o["price_conflict"] = len(prices.get(current, ())) > 1
        o["prior_conflict"] = len(prices.get(prior, ())) > 1
        o["price_usable"] = bool(valid and current and not o["price_conflict"] and not o["issues"])
        o["prior_usable"] = bool(o["price_usable"] and prior and not o["prior_conflict"])
        for field in ("identity_conflict", "price_conflict", "prior_conflict", "duplicate"):
            if o[field]:
                o["issues"].append(field)
        if current is None:
            o["issues"].append("no_comparable_price")
        if prior is None:
            o["issues"].append("no_comparable_prior")
        o["issues"].sort()
    return out
