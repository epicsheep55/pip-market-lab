"""Verify archived nominations only. No decisions are inferred from positions or sales."""

import csv
from datetime import UTC, datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


RECEIPT = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")
VALID = ("", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
PICKS = ("decision", *FEEDS)
REVIEWS = ("window", "signal", "execution", "mode", "micro", "decision", "symbol", "status", "used")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _verified(path, expected):
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == expected, "changed archive: " + path.name)
    return data


def _csv(data, columns):
    reader = csv.reader(StringIO(data.decode("utf-8"), newline=""), strict=True)
    _require(tuple(next(reader, ())) == columns, "unexpected header")
    for row in reader:
        _require(len(row) == len(columns), "incorrect column count")
        yield row


def _clock():
    start = int(datetime(2025, 8, 1, tzinfo=UTC).timestamp())
    stop = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp())
    ticks = range(start, stop, 21_600)
    _require(len(ticks) == 1948, "decision denominator")
    return {datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ"): t for t in ticks}


def _picks(rows, clock):
    result = {feed: {} for feed in FEEDS}
    for row in rows:
        stamp = row[0]
        _require(stamp in clock, "off-calendar decision")
        t = clock[stamp]
        for feed, chosen in zip(FEEDS, row[1:], strict=True):
            _require(t not in result[feed], "duplicate nomination slot")
            _require(chosen in VALID, "invalid nomination")
            result[feed][t] = chosen
    expected = set(clock.values())
    _require(all(set(d) == expected for d in result.values()), "incomplete nomination calendar")
    return result


def _matched(rows, clock, picks):
    # A matched daily review at each fee independently witnesses the same choice.
    # Do not filter by status, including busy or late, or by the old usage flag.
    seen = {(feed, charge): set() for feed in FEEDS for charge in CHARGES}
    for window, signal, execution, mode, charge, stamp, symbol, _status, _used in rows:
        if window != "full" or signal != execution or mode != "daily":
            continue
        key = signal, charge
        _require(key in seen and stamp in clock, "unexpected matched review")
        t = clock[stamp]
        _require(t not in seen[key], "duplicate matched review")
        _require(picks[signal][t] == symbol, "archived choice differs")
        seen[key].add(t)
    expected = set(clock.values())
    _require(all(times == expected for times in seen.values()), "incomplete matched reviews")


def load(lab):
    source = Path(lab) / "progress50" / "source"
    receipt = json.loads(_verified(source / "Receipt.json", RECEIPT))
    inputs = json.loads(_verified(source / "Cost-inputs.json", receipt["inputs"]))
    choices = json.loads(_verified(source / "Choices.json", inputs["source/Choices.json"]))
    raw_picks = _verified(source / "Picks.csv", choices["files"]["Picks.csv"])
    raw_reviews = _verified(source / "Reviews.csv", receipt["files"]["Reviews.csv"])
    clock = _clock()
    picks = _picks(_csv(raw_picks, PICKS), clock)
    _matched(_csv(raw_reviews, REVIEWS), clock, picks)
    return {feed: {t: picks[feed][t] for t in clock.values()} for feed in FEEDS}


def tests():
    """Synthetic clock and join tests only. No archived decisions are loaded."""
    calendar = _clock()
    if (len(calendar), next(iter(calendar)), next(reversed(calendar))) != (
            1948, "2025-08-01T00:00Z", "2026-11-30T18:00Z"):
        raise AssertionError("full clock")
    complete = [(stamp, "", "") for stamp in calendar]
    if any(len(x) != 1948 for x in _picks(complete, calendar).values()):
        raise AssertionError("blank slots")

    a, b, c = list(calendar)[:3]
    clock = {stamp: calendar[stamp] for stamp in (a, b, c)}
    fixture = [(a, "BTC", "ETH"), (b, "SOL", "SOL"), (c, "", "")]
    picks = _picks(fixture, clock)
    witness = [
        ("full", feed, feed, "daily", charge, stamp, picks[feed][clock[stamp]], status, "")
        for feed in FEEDS for charge in CHARGES
        for stamp, status in ((a, "busy"), (b, "late"), (c, "blank"))
    ]
    _matched(witness, clock, picks)
    if picks["kucoin"][clock[a]] != "BTC" or picks["binance"][clock[a]] != "ETH":
        raise AssertionError("feeds conflated")

    def changed(index, col, value):
        altered = list(witness)
        row = list(altered[index])
        row[col] = value
        altered[index] = tuple(row)
        return altered

    malformed_picks = [
        (complete[:-1], calendar),
        (complete + [("2026-12-01T00:00Z", "", "")], calendar),
        (complete[:-1] + complete[:1], calendar),
        ([("2025-08-01T01:00Z", "", "")] + fixture[1:], clock),
        ([(a, "OTHER", "ETH")] + fixture[1:], clock),
    ]
    malformed_reviews = [
        witness[:-1], witness + witness[:1], changed(0, 6, ""), changed(1, 6, "BTC"),
        changed(2, 6, "ZEC"), changed(3, 4, "0"), changed(4, 5, "2025-08-01T01:00Z"),
        changed(5, 0, "restart"), changed(6, 2, "kucoin"), changed(7, 3, "continuation"),
        changed(8, 4, "201"), changed(9, 6, "BTC"),
    ]
    for fun, args in [
        *((_picks, pair) for pair in malformed_picks),
        *((_matched, (rows, clock, picks)) for rows in malformed_reviews),
    ]:
        try:
            fun(*args)
        except ValueError:
            continue
        raise AssertionError("accepted malformed " + fun.__name__)
    return 3 + len(malformed_picks) + len(malformed_reviews)
