"""PIP-400. Bind PIP-388 nominations only, preserving explicit abstentions."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from io import StringIO
import json
from pathlib import Path


FEEDS = ("kucoin", "binance")
NAMES = frozenset("BNB BTC ETH SOL TAO XRP ZEC".split())
HEADER = ("decision", *FEEDS)
START = datetime(2025, 8, 1, tzinfo=UTC)
RESTART = datetime(2026, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
STEP = timedelta(hours=6)


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _calendar(start, end):
    return tuple((start + i * STEP).strftime("%Y-%m-%dT%H:%MZ")
                 for i in range((end - start) // STEP))


def _read(data, dates):
    rows = csv.reader(StringIO(data.decode("ascii"), newline=""), strict=True)
    _need(tuple(next(rows, ())) == HEADER, "Unexpected nomination columns")
    result = {}
    for row, expected in zip(rows, dates, strict=True):
        _need(len(row) == 3 and row[0] == expected, "Missing, duplicate or shifted UTC review")
        for feed, symbol in zip(FEEDS, row[1:], strict=True):
            _need(symbol == "" or symbol in NAMES, "Unknown or malformed nomination")
            result[feed, expected] = symbol
    return result


def _bind(primary, independent, counts, dates, suffix):
    _need(suffix and dates[-len(suffix):] == suffix, "Wrong restart calendar")
    schedule = _read(primary, dates)
    _need(schedule == _read(independent, dates), "Nominations disagree")
    _need(set(counts) == {f"{f}|{w}" for f in FEEDS for w in ("full", "restart")},
          "Incomplete archived nomination groups")
    for feed in FEEDS:
        for window, hours in (("full", dates), ("restart", suffix)):
            prior = counts[f"{feed}|{window}"]
            tally = Counter(schedule[feed, t] for t in hours)
            blanks = tally.pop("", 0)
            _need(prior["tested"] == len(hours) and prior["selected"] == len(hours) - blanks
                  and prior["names"] == dict(tally), "Archived nomination totals disagree")
    return schedule


def load(p: Path) -> dict[tuple[str, str], str]:
    root = p / "ideas" / "round47"
    full, restart = _calendar(START, END), _calendar(RESTART, END)
    _need((len(full), len(restart)) == (1948, 488), "Unexpected calendar boundaries")
    return _bind((root / "breadth/Choices.csv").read_bytes(),
                 (root / "critic/Choices.csv").read_bytes(),
                 json.loads((root / "Freeze.json").read_bytes())["counts"], full, restart)


def tests():
    """Synthetic calendars and prior totals only. No archive access."""
    dates = ("2026-07-31T18:00Z", "2026-08-01T00:00Z", "2026-08-01T06:00Z")
    suffix = dates[1:]
    meta = {
        "kucoin|full": dict(tested=3, selected=2, names={"ETH":1, "TAO":1}),
        "kucoin|restart": dict(tested=2, selected=1, names={"TAO":1}),
        "binance|full": dict(tested=3, selected=1, names={"BTC":1}),
        "binance|restart": dict(tested=2, selected=1, names={"BTC":1}),
    }
    header = b"decision,kucoin,binance\n"
    rows = [f"{t},{s}\n".encode("ascii") for t,s in zip(dates, ("ETH,", ",BTC", "TAO,"), strict=True)]
    good = header + b"".join(rows)
    result = _bind(good, good.replace(b"\n", b"\r\n"), meta, dates, suffix)
    assert list(result) == [(feed,t) for t in dates for feed in FEEDS]
    assert list(result.values()) == ["ETH", "", "", "BTC", "TAO", ""]
    full, recent = _calendar(START, END), _calendar(RESTART, END)
    assert (len(full), full[0], full[-1]) == (1948, "2025-08-01T00:00Z", "2026-11-30T18:00Z")
    assert len(recent) == 488 and recent == full[-488:] and recent[0] == dates[1]

    malformed = (
        good.replace(b"kucoin,binance", b"binance,kucoin"),
        header + rows[0] + rows[0] + rows[2],
        header + rows[1] + rows[0] + rows[2],
        header + rows[0] + rows[2],
        good + rows[-1],
        good.replace(b"06:00Z", b"07:00Z"),
        good.replace(b"06:00Z", b"06:00+00:00"),
        good.replace(b"ETH", b"other"),
        good.replace(b"ETH", b" ETH"),
        good.replace(b"TAO,", b"TAO"),
        good.replace(b"TAO,", b"TAO,,"),
    )
    bad = [(blob, blob, meta, dates, suffix) for blob in malformed]
    bad += [
        (good, good.replace(b"ETH", b"BTC"), meta, dates, suffix),
        (good, good, meta, dates, dates[:2]),
        (good, good, {k:v for k,v in meta.items() if k != "binance|restart"}, dates, suffix),
    ]
    for change in (dict(tested=1), dict(selected=0), dict(names={"ETH":1})):
        changed = meta | {"kucoin|restart":meta["kucoin|restart"] | change}
        bad.append((good, good, changed, dates, suffix))
    for i, args in enumerate(bad):
        try:
            _bind(*args)
        except ValueError:
            continue
        raise AssertionError(f"Invalid nomination fixture accepted at {i}")
    return 4 + len(bad)
