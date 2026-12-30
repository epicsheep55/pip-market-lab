"""Validate the minimized entry envelope. No broker, I/O on messages or quote analysis."""
import json
import math
from pathlib import Path
from runpy import run_path


API = run_path(str(Path(__file__).resolve().with_name("metadata.py")))
ns = API["ns"]
audit = API["audit"]
START = ns("2026-12-30T17:38:00Z")
END = ns("2026-12-30T17:40:00Z")
SECOND = 1_000_000_000
FIXED = {
    "mode": "entry", "server": "Alpaca Trading Paper", "currency": "USD", "feed": "iex",
    "symbols": list(API["TRACKED"]),
    "plan_sha256": "ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030",
    "quote_rules_sha256": "5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6",
    "reader_sha256": "f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03",
    "client_sha256": "fec77e622ad6f7f56da64dfc0cfc52adc0b5e2d86fe05c70460c2ec1c3d2c330",
}
FIELDS = frozenset(FIXED) | {
    "started", "research_only", "orders", "clock_seen", "clock_utc", "news_start",
    "news_seen", "news_page", "quote_start", "quote_seen", "quote_page", "in_window", "is_open",
}


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate field")
    return result


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Nonfinite value")
    return value


def _closed():
    return audit(None, seen=None, asof=None, more=None) | {"envelope_valid": False}


def check_entry(raw):
    """Return only aggregate counts and roster labels. Missing evidence never selects."""
    if type(raw) is not bytes or not 2 <= len(raw) <= 2_000_000:
        return _closed()
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=_finite, parse_float=_finite)
        if type(data) is not dict or data.keys() != FIELDS:
            return _closed()
        if any(data[k] != v for k, v in FIXED.items()):
            return _closed()
        if any(data[k] is not True for k in ("research_only", "in_window", "is_open")):
            return _closed()
        if type(data["orders"]) is not int or data["orders"] != 0:
            return _closed()
        start, clock, news, before, quote = (ns(data[k]) for k in (
            "started", "clock_seen", "news_seen", "quote_start", "quote_seen"))
        if not START <= start <= clock <= news <= before <= quote < END:
            return _closed()
        provider = ns(data["clock_utc"])
        if abs(provider - clock) > 30 * SECOND or not 0 <= quote - provider <= 30 * SECOND:
            return _closed()
        if ns(data["news_start"]) != clock // SECOND * SECOND - API["DAY"]:
            return _closed()
        page = data["news_page"]
        if (type(page) is not dict or page.keys() != {"news","more"}
                or type(page["more"]) is not bool or type(page["news"]) is not list
                or len(page["news"]) > 50):
            return _closed()
        prices = data["quote_page"]
        if (type(prices) is not dict or prices.keys() != {"quotes"}
                or type(prices["quotes"]) is not dict
                or not prices["quotes"].keys() <= set(API["TRACKED"])):
            return _closed()
        return audit(page["news"], seen=data["news_seen"], asof=data["quote_seen"],
                     more=page["more"]) | {"envelope_valid": True}
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        return _closed()
