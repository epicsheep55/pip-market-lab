"""PIP-400. Exact hourly coverage for the fixed full PIP-388 calendar."""

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
import re


START = datetime(2025, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
FEEDS = ("kucoin", "binance")
COINS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
HEADER = ["feed", "symbol", "hour", "open", "low", "close"]
NUMBER = re.compile(r"[0-9]+(?:[.][0-9]+)?")


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%MZ")


def _coverage(choices):
    calendar = {}
    decision = START
    while decision < END:
        calendar[_iso(decision)] = decision
        decision += 6 * HOUR
    if len(calendar) != 1948 or choices.keys() != {
            (feed, stamp) for feed in FEEDS for stamp in calendar}:
        raise ValueError("incomplete or shifted nomination calendar")
    needed = set()
    for (feed, stamp), symbol in choices.items():
        if symbol == "":
            continue
        if symbol not in COINS:
            raise ValueError("unknown nominated symbol")
        decision = calendar[stamp]
        if decision + 25 * HOUR >= END:
            continue
        # Occupancy is path dependent. Preserve every potential appointment.
        for offset in (-1, *range(1, 26)):
            needed.add((feed, symbol, _iso(decision + offset * HOUR)))
    return needed


def _parse(stream, needed):
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != HEADER:
        raise ValueError("unexpected hourly columns")
    result = {}
    for feed, symbol, hour, opening, low, close in rows:
        key = feed, symbol, hour
        if key not in needed:
            raise ValueError(f"unexpected archived hour {key}")
        if key in result:
            raise ValueError(f"duplicate archived hour {key}")
        cells = (opening, low, close)
        if not all(NUMBER.fullmatch(raw) for raw in cells):
            raise ValueError(f"invalid price text {key}")
        op, lo, cl = map(Decimal, cells)
        if not 0 < lo <= min(op, cl):
            raise ValueError(f"invalid hourly prices {key}")
        result[key] = dict(open=op, low=lo, close=cl)
    if len(result) != len(needed):
        raise ValueError(f"missing {len(needed) - len(result)} archived hours")
    return result


def load(p: Path, choices: dict):
    """The lead verifies the input digest. This reader never fills a gap."""
    needed = _coverage(choices)
    path = p / "ideas" / "round47" / "critic" / "Hours.csv"
    with path.open("r", encoding="ascii", newline="") as stream:
        return _parse(stream, needed)


def tests():
    """Synthetic clocks and prices only."""
    empty = {(feed, _iso(START + 6 * i * HOUR)): "" for feed in FEEDS for i in range(1948)}
    first = "kucoin", "2025-08-01T00:00Z"
    second = "kucoin", "2025-08-01T06:00Z"
    latest = "binance", "2026-11-29T18:00Z"
    late = "binance", "2026-11-30T00:00Z"
    appointments = empty | {first: "ETH", second: "ETH", latest: "SOL", late: "BTC"}
    needed = _coverage(appointments)
    checks = {
        "blanks": not _coverage(empty),
        "overlap union": len(needed) == 32 + 26,
        "first prior": ("kucoin", "ETH", "2025-07-31T23:00Z") in needed,
        "own decision excluded": ("kucoin", "ETH", "2025-08-01T00:00Z") not in needed,
        "first opening": ("kucoin", "ETH", "2025-08-01T01:00Z") in needed,
        "overlapping last": ("kucoin", "ETH", "2025-08-02T07:00Z") in needed,
        "last valid exit": ("binance", "SOL", "2026-11-30T19:00Z") in needed,
        "late excluded": all(symbol != "BTC" for _, symbol, _ in needed),
    }
    for label, ok in checks.items():
        if not ok:
            raise AssertionError(label)
    header = "feed,symbol,hour,open,low,close\n"
    data = ["%s,%s,%s,15.0001,14.1,14.1\n" % key for key in sorted(needed)]
    rows = _parse(StringIO(header + "".join(reversed(data))), needed)
    if rows.keys() != needed or any(
            r != dict(open=Decimal("15.0001"), low=Decimal("14.1"), close=Decimal("14.1"))
            or any(type(x) is not Decimal for x in r.values()) for r in rows.values()):
        raise AssertionError("exact fields")

    one = {min(needed)}
    row = data[0]
    malformed = [header, header + row * 2, header + row + row.replace("15.0001", "16"),
                 header.replace("low", "high") + row, header + row.strip() + ",1\n"]
    for old, new in (("binance", "kucoin"), ("SOL", "BTC"), (":00Z", ":01Z"),
                     ("15.0001", "0"), ("15.0001", "14"), ("15.0001", "NaN"),
                     ("14.1,14.1", "0,14.1"), ("14.1,14.1", "14.1,14"),
                     ("14.1,14.1", "14.1,"), ("14.1,14.1", "14.1,Infinity")):
        malformed.append(header + row.replace(old, new))
    for text in malformed:
        try:
            _parse(StringIO(text), one)
        except ValueError:
            continue
        raise AssertionError("malformed hour accepted")
    incomplete = empty.copy()
    del incomplete[first]
    bad_choices = [incomplete, incomplete | {("kucoin", "2025-08-01T01:00Z"): "ETH"},
                   empty | {first: "UNKNOWN"}, empty | {late: None}]
    for choices in bad_choices:
        try:
            _coverage(choices)
        except ValueError:
            continue
        raise AssertionError("malformed calendar accepted")
    return len(checks) + 1 + len(malformed) + len(bad_choices)
