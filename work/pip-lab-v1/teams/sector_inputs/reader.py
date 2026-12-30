"""PIP-48 offline input challenge. No network, strategy or account code."""

from calendar import timegm
from collections import Counter
from csv import Error as CSVError, reader
from datetime import date
from decimal import Decimal, localcontext
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from itertools import zip_longest
import re
from zipfile import BadZipFile, ZipFile


BASKETS = {
    "next": ("DOGEUSDT", "DOTUSDT", "ICPUSDT", "LINKUSDT", "MATICUSDT", "TONUSDT", "TRXUSDT"),
    "upper": ("ADAUSDT", "AVAXUSDT", "BNBUSDT", "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"),
}
MONTHS = tuple(f"{2024 + i // 12}-{1 + i % 12:02d}" for i in range(35))
HEADER = ["symbol", "utc", "open", "high", "low", "close"]
ZIP_LIMIT, CSV_LIMIT = 250_000, 350_000
SECOND = 1_000_000
HOUR = 3_600 * SECOND


class InvalidInput(ValueError):
    """A structural failure blocks the audit. Never report it as missing data."""


def require(condition, message):
    if not condition:
        raise InvalidInput(message)


def month_limits(month):
    require(month in MONTHS, "unplanned month")
    start = date.fromisoformat(month + "-01")
    after = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return timegm(start.timetuple()), timegm(after.timetuple())


def integer(text):
    require(re.fullmatch(r"[0-9]{1,19}", text), "invalid unsigned integer")
    return int(text)


def decimal(text):
    require(len(text) <= 64 and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text),
            "invalid decimal")
    return Decimal(text)


def prices_ok(prices):
    o, h, l, c = prices
    return 0 < l <= min(o, c) <= max(o, c) <= h


def turnover_ok(base, quote, prices):
    # Cross multiply within a precision bound greater than 2 * 64 + 4.
    # This keeps the exact inclusive endpoints, even for sub-cent assets.
    _, h, l, _ = prices
    return l * base * 999 <= quote * 1000 <= h * base * 1001


def decode(row, month, start, after):
    require(len(row) == 12, "archive field count")
    scale = 1000 if month < "2025-01" else 1
    left = integer(row[0]) * scale
    right = (integer(row[6]) + 1) * scale  # Inclusive close converted to exclusive.
    require(start * SECOND <= left < after * SECOND, "opening outside month or wrong clock")
    require(10**15 <= right < 10**16, "wrong closing clock")
    require(right > left, "inverted interval")
    prices = tuple(map(decimal, row[1:5]))
    base, quote = decimal(row[5]), decimal(row[7])
    trades = integer(row[8])
    bought, paid = decimal(row[9]), decimal(row[10])
    decimal(row[11])  # Ignore field must still be numeric.
    bad = set()
    if left % HOUR:
        bad.add("off_hour")
    if right - left != HOUR or right > after * SECOND:
        bad.add("endpoint")
    if not prices_ok(prices):
        bad.add("prices")
    if min(base, quote, trades) <= 0:
        bad.add("activity")
    elif not turnover_ok(base, quote, prices):
        bad.add("turnover")
    if (not (0 <= bought <= base and 0 <= paid <= quote)
            or (bought == 0) != (paid == 0)
            or (bought > 0 and not turnover_ok(bought, paid, prices))):
        bad.add("taker")
    return left, right, prices, bad


def verified_month(blob, expected_sha256, symbol, month):
    """Return decoded intervals only after archive identity and structure pass."""
    require(any(symbol in names for names in BASKETS.values()), "unplanned symbol")
    start, after = month_limits(month)
    require(0 < len(blob) <= ZIP_LIMIT, "archive byte limit")
    require(sha256(blob).hexdigest() == expected_sha256, "archive checksum")
    try:
        with ZipFile(BytesIO(blob)) as archive:
            members = archive.infolist()
            require(len(members) == 1, "archive member count")
            member = members[0]
            require(member.orig_filename == f"{symbol}-1h-{month}.csv", "wrong archive member")
            require(0 < member.file_size <= CSV_LIMIT, "member byte limit")
            with archive.open(member) as source:
                payload = source.read(CSV_LIMIT + 1)
            require(len(payload) == member.file_size, "member size discrepancy")
        result = []
        with TextIOWrapper(BytesIO(payload), encoding="ascii", newline="") as stream, localcontext() as ctx:
            ctx.prec = 160
            for row in reader(stream, strict=True):
                interval = decode(row, month, start, after)
                require(not result or result[-1][0] < interval[0], "source order")
                result.append(interval)
        require(result, "empty member")
        return result
    except (BadZipFile, CSVError, UnicodeError) as exc:
        raise InvalidInput("archive structure or encoding") from exc


def usable_hours(intervals, counts):
    """Check all source intervals, including invalid ones, in source order.

    The previous maximum end covers a long candle enclosing multiple rows.
    Looking ahead one opening marks the earlier half of each collision too.
    Keep this iterator continuous across month boundaries within one symbol.
    """
    source = iter(intervals)
    current = next(source, None)
    furthest = 0
    while current is not None:
        following = next(source, None)
        left, right, prices, reasons = current
        if following:
            require(following[0] > left, "source order")
        flags = set(reasons)
        if furthest > left or (following and right > following[0]):
            flags.add("overlap")
        furthest = max(furthest, right)
        counts["source_rows"] += 1
        if flags:
            counts["discarded_rows"] += 1
            counts.update(flags)
        else:
            counts["usable_hours"] += 1
            yield left // SECOND, prices
        current = following


def crosscheck(stream, group, expected):
    """Compare every supplied row to the independently rebuilt eligible stream."""
    require(group in BASKETS, "unknown basket")
    rows = reader(stream, strict=True)
    require(next(rows, None) == HEADER, "prepared header")
    earliest = month_limits(MONTHS[0])[0]
    cutoff = month_limits(MONTHS[-1])[1]
    last = None
    seen = Counter({name: 0 for name in BASKETS[group]})
    for index, (actual, rebuilt) in enumerate(zip_longest(rows, expected), 2):
        require(actual is not None and rebuilt is not None, f"prepared length at line {index}")
        require(len(actual) == 6, f"prepared fields at line {index}")
        symbol = actual[0]
        utc = integer(actual[1])
        require(symbol in seen, f"prepared membership at line {index}")
        require(earliest <= utc < cutoff and utc % 3600 == 0, f"prepared clock at line {index}")
        key = symbol, utc
        require(last is None or key > last, f"prepared order at line {index}")
        prices = tuple(map(decimal, actual[2:]))
        require(prices_ok(prices), f"prepared OHLC at line {index}")
        require((symbol, utc, prices) == rebuilt, f"prepared data mismatch at line {index}")
        seen[symbol] += 1
        last = key
    return dict(seen)
