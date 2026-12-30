"""PIP-364. Validate every archived hour and retain only D-1 decision closes.

teams/quantity_hold/source.py pins the seven CSVs in Source.json. Follow
replay.py:21-45,93-121 for dates, fields and validity. Turnover outside
the approximate price band was a warning there, not a missing bar.
"""
import csv
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite


H = 3600
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
HEADER = "epoch,open,high,low,close,volume,turnover"
SOURCE = "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e"
RULES = "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"


def _day(year, month, day):
    return int(datetime(year, month, day, tzinfo=UTC).timestamp())


LEFT, RIGHT = _day(2025, 7, 25), _day(2026, 12, 28)
REVIEWS = range(_day(2025, 8, 1), _day(2026, 12, 1), 6 * H)


def _metadata(path, pin):
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"Changed metadata: {path.name}")
    return json.loads(data)


def _read(stream, pin, left, right, reviews):
    digest = sha256()

    def lines():
        for line in stream:
            digest.update(line)
            yield line.decode("ascii")

    records = csv.reader(lines(), strict=True)
    if next(records, None) != HEADER.split(","):
        raise ValueError("KuCoin header mismatch")
    closes = {}
    expected = left
    for row in records:
        if (len(row) != 7 or not row[0].isdigit() or expected >= right
                or int(row[0]) != expected or expected % H):
            raise ValueError(f"Expected exactly one bar at {expected}")
        try:
            fields = tuple(map(Decimal, row[1:]))
        except InvalidOperation as exc:
            raise ValueError(f"Nonnumeric bar at {expected}") from exc
        # Only the archived validity check uses binary64. Preserve the
        # original Decimal directly for every downstream size calculation.
        if any(not n.is_finite() or n <= 0 or not 0 < float(n) or
               not isfinite(float(n)) for n in fields):
            raise ValueError(f"Inactive or nonfinite bar at {expected}")
        opening, high, low, close, _, _ = fields
        if not (low <= opening <= high and low <= close <= high):
            raise ValueError(f"OHLC bounds at {expected}")
        decision = expected + H
        if decision in reviews:
            closes[decision] = close
        expected += H
    if expected != right or tuple(closes) != tuple(reviews):
        raise ValueError("Incomplete KuCoin archive or decision calendar")
    if digest.hexdigest() != pin:
        raise ValueError("KuCoin CSV hash mismatch")
    return closes


def load(lab):
    root = lab / "teams" / "quantity_hold"
    source = _metadata(root / "Source.json", SOURCE)
    rules = _metadata(root / "Rules.json", RULES)
    if (tuple(rules) != NAMES or set(source["sha256"]) != set(NAMES)
            or source["stopped"] is not False or source["missing"] != dict.fromkeys(NAMES, 0)):
        raise ValueError("Incomplete KuCoin source or inconsistent symbols")
    result = {}
    for symbol in rules:
        with (lab / "venue_public" / (symbol + ".csv")).open("rb") as stream:
            result[symbol] = _read(stream, source["sha256"][symbol], LEFT, RIGHT, REVIEWS)
    return result


def tests():
    header = (HEADER + "\n").encode("ascii")
    bars = [f"{i*H},2,20,1,{i+1}.0100,2,4\n".encode("ascii") for i in range(15)]
    reviews = range(2*H, 14*H, 6*H)

    def read(body, pin=None):
        return _read(BytesIO(body), pin or sha256(body).hexdigest(), 0, 15*H, reviews)

    data = header + b"".join(bars)
    closes = read(data)
    assert closes == {2*H: Decimal("2.0100"), 8*H: Decimal("8.0100")}
    assert all(v.as_tuple().exponent == -4 for v in closes.values())
    assert len(REVIEWS) == 1948 and REVIEWS[0] - H == _day(2025, 7, 31) + 23*H
    assert REVIEWS[-1] - H == _day(2026, 11, 30) + 17*H

    def replace(i, new):
        return header + b"".join(bars[:i] + [new] + bars[i+1:])

    bad = (
        (data, "0" * 64),
        (data.replace(b"epoch", b"date"), None),
        (replace(0, b""), None),
        (replace(1, b""), None),
        (replace(5, b""), None),
        (replace(14, b""), None),
        (replace(6, bars[5]), None),
        (replace(6, bars[6].replace(b"21600", b"21601")), None),
        (data + b"54000,1,1,1,1,1,1\n", None),
        (replace(0, b"0,2,20,1,2,1\n"), None),
        (replace(1, b"3600,2,20,1,21,1,1\n"), None),
        (replace(0, b"0,0.5,20,1,2,1,1\n"), None),
        (replace(0, b"0,2,20,1,2,0,1\n"), None),
        (replace(0, b"0,2,20,1,2,1,-1\n"), None),
        (replace(1, b"3600,2,20,1,NaN,1,1\n"), None),
        (replace(0, b"0,2,20,1,2,1,invalid\n"), None),
        (replace(0, b"0,2,20,1,2,1e999,1\n"), None),
        (replace(0, b"0,2,20,1,2,1,1e-999\n"), None),
    )
    for i, (body, pin) in enumerate(bad):
        try:
            read(body, pin)
        except ValueError:
            continue
        raise AssertionError(f"Invalid synthetic archive accepted at index {i}")
    return 4 + len(bad)
