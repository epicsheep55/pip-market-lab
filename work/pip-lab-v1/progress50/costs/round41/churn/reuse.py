"""Recover PIP-364 eligibility only from its raw (left, right] price intervals.

round39/limits.py:summarize binds the UTC decision and original Decimal text
with an ASCII comma and LF. Its mask is one binary byte per decision in order.
"""
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256


_DATES = tuple(range(int(datetime(2025, 8, 1, tzinfo=UTC).timestamp()),
                     int(datetime(2026, 12, 1, tzinfo=UTC).timestamp()), 21_600))


def _one(rows, **labels):
    matches = [row for row in rows if all(type(row.get(k)) is type(v) and row[k] == v
                                          for k, v in labels.items())]
    if len(matches) != 1:
        raise ValueError("missing or duplicate prior label")
    return matches[0]


def baseline(prior, feed, symbol, extra, prices):
    if (feed not in ("kucoin", "binance") or type(extra) is not int or extra not in (0, 200)
            or symbol not in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")):
        raise ValueError("unexpected study label")
    row = _one(prior["rows"], feed=feed, symbol=symbol, extra_micro=extra)
    intervals = _one(prior["intervals"], symbol=symbol, extra_micro=extra)
    if (len(_DATES) != 1948 or len(prices) != 1948 or any(type(d) is not int for d in prices)
            or tuple(sorted(prices)) != _DATES):
        raise ValueError("decision clock mismatch")
    if (any(type(row.get(k)) is not int for k in ("decisions", "accepted", "refused"))
            or row["decisions"] != 1948 or row["accepted"] + row["refused"] != 1948):
        raise ValueError("prior denominator mismatch")

    stamped = sha256()
    for d in _DATES:
        close = prices[d]
        if type(close) is not Decimal or not close.is_finite() or close <= 0:
            raise ValueError("missing or invalid close")
        stamped.update(f"{d},{close}\n".encode("ascii"))
    if stamped.hexdigest() != row.get("closes_sha256"):
        raise ValueError("prior close bytes mismatch")

    spans = []
    for left, right in intervals["raw_open_left_closed_right"]:
        if type(left) is not str or type(right) is not str:
            raise ValueError("expected rational strings")
        lo, hi = Fraction(left), Fraction(right)
        if not 0 <= lo < hi or (spans and lo < spans[-1][1]):
            raise ValueError("invalid or overlapping intervals")
        spans.append((lo, hi))
    if not spans:
        raise ValueError("missing exact intervals")
    mask = {}
    for d in _DATES:
        price = Fraction(prices[d])
        mask[d] = any(lo < price <= hi for lo, hi in spans)
    if sha256(bytes(mask.values())).hexdigest() != row.get("mask_sha256"):
        raise ValueError("prior ordered mask mismatch")
    if sum(mask.values()) != row["accepted"]:
        raise ValueError("prior accepted count mismatch")
    return mask


def tests():
    """Invented repeating cycle with two intervals and an internal price gap."""
    first = int(datetime(2025, 8, 1, tzinfo=UTC).timestamp())
    dates = [first + i * 21_600 for i in range(1948)]
    texts = ("1.00", "1.00000000000000000001", "1.50", "1.50000000000000000001",
             "2", "2.0001", "2.5", "2.5001")
    flags = (b"\x00\x01\x01\x00\x00\x01\x01\x00" * 244)[:1948]
    prices = {d: Decimal(texts[i % 8]) for i, d in enumerate(dates)}
    raw = "".join(str(d) + "," + texts[i % 8] + "\n" for i, d in enumerate(dates)).encode("ascii")
    row = dict(feed="kucoin", symbol="SOL", extra_micro=0, decisions=1948,
               accepted=sum(flags), refused=1948 - sum(flags),
               closes_sha256=sha256(raw).hexdigest(), mask_sha256=sha256(flags).hexdigest())
    window = dict(symbol="SOL", extra_micro=0, cents=[[1, 999]],
                  raw_open_left_closed_right=[["1", "3/2"], ["2", "5/2"]])
    prior = dict(rows=[row], intervals=[window])
    result = baseline(prior, "kucoin", "SOL", 0, dict(reversed(prices.items())))
    if list(result) != dates or any(result[d] is not bool(v) for d, v in zip(dates, flags, strict=True)):
        raise AssertionError("boundary, gap or order mismatch")
    count = 1

    def reject(label, values=prices, saved=prior):
        nonlocal count
        try:
            baseline(saved, "kucoin", "SOL", 0, values)
        except ValueError:
            count += 1
            return
        raise AssertionError(label)

    reject("changed decimal scale", {**prices, first: Decimal("1.0")})
    reject("different close, unchanged verdict", {**prices, first: Decimal(".99")})
    reject("candle label instead of decision", {d - 3600: p for d, p in prices.items()})
    reject("missing date", {d: p for d, p in prices.items() if d != first})
    reject("extra date", {**prices, first - 21_600: Decimal("1")})
    reject("invalid close", {**prices, first: Decimal("NaN")})
    reject("wrong fee label", saved=dict(prior, intervals=[dict(window, extra_micro=200)]))
    reject("duplicate row", saved=dict(prior, rows=[row, row]))
    reject("duplicate interval label", saved=dict(prior, intervals=[window, window]))
    for change in (dict(feed="binance"), dict(symbol="ETH"), dict(extra_micro=False),
                   dict(decisions=1947), dict(refused=row["refused"] - 1),
                   dict(accepted=row["accepted"] + 1, refused=row["refused"] - 1),
                   dict(mask_sha256=sha256(flags[1:] + flags[:1]).hexdigest()),
                   dict(mask_sha256=sha256(bytes(48 + b for b in flags)).hexdigest()),
                   dict(closes_sha256=sha256(raw.replace(b"\n", b"\r\n")).hexdigest())):
        reject(tuple(change), saved=dict(prior, rows=[dict(row, **change)]))
    return count
