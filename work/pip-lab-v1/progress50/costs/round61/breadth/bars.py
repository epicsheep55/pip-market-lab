"""PIP-431. Match held hours exactly. Parse only the price the caller requests."""

import csv
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
import re


FIELDS = ("open", "low", "close")
HEADER = ("feed", "symbol", "hour", *FIELDS)
HOUR = timedelta(hours=1)


def _hour(text):
    if type(text) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00Z", text):
        raise ValueError("expected an exact UTC hour")
    return datetime.fromisoformat(text)


def _held(sales):
    keys = set()
    for sale in sales:
        feed, symbol = sale.get("feed"), sale.get("symbol")
        if feed not in ("kucoin", "binance") or type(symbol) is not str or not symbol:
            raise ValueError("missing or invalid lot identity")
        entry, exit_hour = _hour(sale.get("entry")), _hour(sale.get("exit"))
        if not entry <= exit_hour <= entry + 72 * HOUR:
            raise ValueError("holding interval outside the recorded sales contract")
        for offset in range((exit_hour-entry) // HOUR + 1):
            hour = (entry + offset * HOUR).strftime("%Y-%m-%dT%H:00Z")
            keys.add((feed, symbol, hour))
    return keys


def _slice(stream, needed):
    rows = csv.reader(stream, strict=True)
    if tuple(next(rows, ())) != HEADER:
        raise ValueError("unexpected archive columns")
    result = {}
    seen = set()
    for row in rows:
        if len(row) < 3:
            raise ValueError("missing archive identity")
        key = tuple(row[:3])
        _hour(key[2])
        if key in seen:
            raise ValueError("duplicate feed, symbol and hour")
        seen.add(key)
        if key not in needed:
            continue
        if len(row) > len(HEADER):
            raise ValueError("unexpected archive fields")
        # Preserve the raw strings. In particular a sale-hour low or close
        # cannot invalidate a timed sale taken at the opening. Missing trailing
        # fields remain blank so a required read can withhold at that hour.
        result[key] = {field: row[i] if i < len(row) else ""
                       for i, field in enumerate(FIELDS, 3)}
    # Do not enforce total coverage here. The caller retains the debit and
    # identifies the first missing hour in the affected chronological path.
    return result


def load(prior: Path, sales):
    needed = _held(sales)
    with (prior / "recovery" / "Hours.csv").open("r", encoding="ascii", newline="") as stream:
        return _slice(stream, needed)


def read(bar, field):
    """Read exactly one recorded field, without consulting neighboring fields."""
    if field not in FIELDS:
        raise ValueError("unknown price field")
    try:
        raw = bar[field]
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("missing hourly field") from exc
    if type(raw) is not str or not raw or raw != raw.strip() or "_" in raw:
        raise ValueError("missing or malformed price text")
    try:
        price = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid price") from exc
    if not price.is_finite() or price <= 0:
        raise ValueError("nonpositive or nonfinite price")
    return price


def tests():
    """Synthetic hours only. No archive is read by these controls."""
    a, b, c, d = [f"2025-08-01T{h:02d}:00Z" for h in range(4)]
    sale = dict(feed="kucoin", symbol="BTC", entry=a, exit=c)
    same = sale | dict(entry=b, exit=b)
    k = lambda t: ("kucoin", "BTC", t)
    held = _held([sale, same, sale])
    header = ",".join(HEADER) + "\n"
    first = f"kucoin,BTC,{a},1.0100,0.85,0.91\n"
    middle = f"kucoin,BTC,{b},0.70,0.69,bad\n"
    last = f"kucoin,BTC,{c},0.71,NaN,-1\n"
    outside = f"kucoin,BTC,{d},bad,bad,bad\n"
    mismatches = middle.replace("kucoin", "binance") + middle.replace("BTC", "ZEC")
    bars = _slice(StringIO(header + last + first + mismatches + outside), held)
    stop = _slice(StringIO(header + middle), _held([same]))
    truncated = _slice(StringIO(header + f"kucoin,BTC,{c},0.71\n"), held)

    class SingleField:
        def __getitem__(self, name):
            if name != "open":
                raise AssertionError("unrequested price accessed")
            return "0.71000"

    controls = {
        "overlapping paths": held == {k(a), k(b), k(c)},
        "same hour": _held([same]) == {k(b)},
        "scheduled exit inclusive": len(_held([sale | dict(exit="2025-08-04T00:00Z")])) == 73,
        "no substitutions": set(bars) == {k(a), k(c)},
        "all raw fields": bars[k(a)] == dict(open="1.0100", low="0.85", close="0.91"),
        "surviving close": read(bars[k(a)], "close") == Decimal("0.91"),
        "timed sale ignores invalid low and close": read(bars[k(c)], "open") == Decimal("0.71"),
        "stop ignores invalid close": read(stop[k(b)], "low") == Decimal("0.69"),
        "timed sale missing trailing fields": read(truncated[k(c)], "open") == Decimal("0.71"),
        "single field precision": read(SingleField(), "open").as_tuple().exponent == -5,
        "empty path": _slice(StringIO(header + first), set()) == {},
    }
    for name, ok in controls.items():
        if not ok:
            raise AssertionError(name)

    invalid = [
        (_slice, (StringIO(header + first + first), held)),
        (_slice, (StringIO(header + first + first.replace("1.0100", "1.1")), held)),
        (_slice, (StringIO(header.replace("low", "high") + first), held)),
        (_slice, (StringIO(header + first.replace(":00Z", ":01Z")), held)),
        (_held, ([sale | dict(exit="2025-08-04T01:00Z")],)),
        (_held, ([sale | dict(entry=c, exit=b)],)),
        (_held, ([sale | dict(entry=a[:-1] + "+00:00")],)),
        (_held, ([sale | dict(feed="other")],)),
        (read, (None, "open")), (read, ({}, "low")), (read, (bars[k(a)], "high")),
        (read, (truncated[k(c)], "close")), (read, (stop[k(b)], "close")),
    ]
    for value in ("", "NaN", "Infinity", "-0.01", "0", "1_000", " 1.00", None, False, 1):
        invalid.append((read, ({"open": value}, "open")))
    for function, args in invalid:
        try:
            function(*args)
        except ValueError:
            continue
        raise AssertionError(("accepted invalid input", function.__name__))
    return len(controls) + len(invalid)
