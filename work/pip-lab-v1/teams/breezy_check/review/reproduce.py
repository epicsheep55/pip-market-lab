"""PIP-154 independent spot replay. Standard library, offline, hourly source ZIPs."""
from __future__ import annotations

import csv
from collections import Counter, namedtuple
from datetime import datetime, UTC
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import zipfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
MANIFEST = LAB.parent / "pip-leap/architecture/manifest.json"
META = LAB / "inputs/majors.json"
TAPE = LAB / "inputs/majors.bin"
CHECKS = {
    MANIFEST: "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078",
    META: "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32",
    TAPE: "7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614",
}
LOOKBACKS = (5, 10, 20, 30, 60, 90, 150, 250, 360)
Bar = namedtuple("Bar", "open high low close")
Trend = namedtuple("Trend", "score available longs shorts extreme r24 rv")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def utc(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def archives(coins):
    """Rebuild bars directly, compare all seven sealed values, and reject any damaged series."""
    files = {p: p.read_bytes() for p in CHECKS}
    assert all(digest(contents) == CHECKS[path] for path, contents in files.items())
    meta = json.loads(files[META])
    assert meta["sha"] == CHECKS[TAPE] and meta["source"] == CHECKS[MANIFEST]
    assert meta["start"] == utc("2024-07-01") and meta["end"] == utc("2026-08-01")
    assert meta["hours"] * 3600 == meta["end"] - meta["start"]
    assert len(files[TAPE]) == meta["hours"] * len(meta["symbols"]) * 56
    provenance = json.loads(files[MANIFEST])["sources"]
    result = {}
    counts = {}
    for coin in coins:
        pair = coin + "USDT"
        base = (LAB.parent / "pip-eight-evidence/macro-archive" if coin == "BTC"
                else MANIFEST.parent / "archive")
        sources = sorted((r for r in provenance if r["symbol"] == pair), key=lambda r: r["month"])
        assert len(sources) == 25
        resolved = {}
        next_hour = meta["start"]
        offset = meta["symbols"].index(pair) * meta["hours"] * 56
        for src in sources:
            name = f"{pair}-1h-{src['month']}.zip"
            assert name == src["file"] and not src["inactive"]
            data = (base / name).read_bytes()
            assert digest(data) == src["sha256"]
            assert (base / (name + ".CHECKSUM")).read_text("ascii").split() == [digest(data), name]
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                assert z.namelist() == [name[:-4] + ".csv"]
                text = z.read(z.namelist()[0]).decode("ascii")
            rows = list(csv.reader(io.StringIO(text)))
            assert src["bars"] == src["hours"] == len(rows)
            assert next_hour == utc(src["month"] + "-01")
            for row in rows:
                assert len(row) == 12
                unit = 10**3 if next_hour < 1735689600 else 10**6
                assert int(row[0]) == next_hour * unit and int(row[6]) + 1 == (next_hour + 3600) * unit
                vector = tuple(float(row[i]) for i in (1, 2, 3, 4, 7, 8, 10))
                assert vector == struct.unpack_from("<7d", files[TAPE], offset)
                assert all(math.isfinite(x) for x in vector)
                candle = Bar(*vector[:4])
                assert 0 < candle.low <= min(candle.open, candle.close) <= max(candle.open, candle.close) <= candle.high
                assert 0 <= vector[-1] <= vector[4] and vector[5] > 0
                resolved[next_hour] = candle
                next_hour += 3600
                offset += 56
        assert next_hour == meta["end"] and len(resolved) == meta["hours"]
        result[coin] = resolved
        counts[coin] = dict(zips=len(sources), rows=len(resolved), sealed_fields=len(resolved) * 7)
    return result, counts


def slice_vote(prices, width):
    """Replay from flat using only the prior closes in each channel."""
    if width >= len(prices):
        return None
    sign = 0
    level = 0.0
    for end in range(width, len(prices)):
        prior = prices[end-width:end]
        bottom, top = min(prior), max(prior)
        centre = (bottom + top) * 0.5
        now = prices[end]
        if sign:
            # Signed prices make both ratchets increase, including a falling short limit.
            level = max(level, sign * centre)
            if sign * now < level:
                sign = 0
        fresh = (now > top) - (now < bottom)
        if fresh and fresh != sign:
            sign, level = fresh, fresh * centre
    return sign


def trend(prices):
    freq = Counter(slice_vote(prices, width) for width in LOOKBACKS)
    last = prices[-1]
    r24 = 100.0 * ((last - prices[-7]) / prices[-7])
    extreme = int(last == max(prices[-60:])) if len(prices) >= 60 else 0
    rv = None
    if len(prices) >= 91:
        logs = [math.log(b / a) for a, b in zip(prices[-91:], prices[-90:])]
        mean = math.fsum(logs) / 90
        rv = 100 * math.sqrt(math.fsum((v - mean)**2 for v in logs) * 2190 / 89)
    return Trend(freq[1] - freq[-1], 9 - freq[None], freq[1], freq[-1], extreme, r24, rv)


def long_ok(point):
    return point.score >= 5 or (point.score in (3, 4) and point.r24 >= -1.0)


def synthetic_signals():
    a = trend(list(range(1, 301)))
    b = trend(list(range(300, 0, -1)))
    flat = trend([10.0] * 300)
    rising_then_fades = [10, 11, 12, 11.5, 11.8, 11.7]
    check = {
        "eight_votes_max": a.available == 8 and a.score == 8 and a.shorts == 0,
        "nine_requires_361": trend(list(range(1, 361))).available == 8
                              and trend(list(range(1, 362))).score == 9,
        "short_votes_count_but_cannot_buy": b.score == -8 and not long_ok(b),
        "strict_break": slice_vote([10, 11, 11], 2) == 0,
        "strict_stop": slice_vote([10, 11, 12, 11.5], 2) == 1,
        "long_ratchet": slice_vote(rising_then_fades, 2) == 0,
        "short_ratchet": slice_vote([30 - n for n in rising_then_fades], 2) == 0,
        "instant_reversal": slice_vote([10, 11, 12, 9], 2) == -1,
        "flat": flat.score == 0 and flat.longs == flat.shorts == 0 and flat.rv == 0,
        "three_exact_minus_one": long_ok(a._replace(score=3, r24=-1.0)),
        "four_under_minus_one": not long_ok(a._replace(score=4, r24=-1.00001)),
        "five_overrides": long_ok(a._replace(score=5, r24=-9.0)),
        "two_cannot_open": not long_ok(a._replace(score=2, r24=12.0)),
    }
    assert all(check.values()), check
    return check


HOUR = 3600
PERIOD = 4 * HOUR
START = utc("2024-08-01")
END = utc("2026-08-01")
COINS = ("BTC", "ETH")
PINNED_PLAN = "3b6e2c6cb1a5cb86cce14ce22c449d6a9534f253e25466299c7ec1ed7c8a7fed"


def get_prices():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    freeze = json.loads((HERE.parent / "Freeze.json").read_bytes())
    assert freeze["localSHA256"]["Plan.md"] == PINNED_PLAN
    for rel, expected in freeze["localSHA256"].items():
        assert digest((HERE.parent / rel).read_bytes()) == expected
    return archives(COINS + ("SOL",))


def calendar(prices):
    start = utc("2024-07-01")
    series = {}
    for token in COINS:
        closes = []
        for t in range(start, END, PERIOD):
            if all((t + h * HOUR) in prices[token] for h in range(4)):
                closes.append(prices[token][t + 3 * HOUR].close)
            else:
                closes.append(None)
        series[token] = closes
    for d in range(START, END, PERIOD):
        stop = (d - start) // PERIOD
        warmup = stop < 300
        labels = {}
        if not warmup:
            for token in COINS:
                sample = series[token][stop-300:stop]
                if None not in sample:
                    assert sample[-1] == prices[token][d-HOUR].close
                    assert sample[-7] == prices[token][d-25*HOUR].close
                    labels[token] = trend(sample)
        status = "warmup" if warmup else "ready" if len(labels) == 2 else "missing"
        eligible = [asset for asset in labels if long_ok(labels[asset])]
        winner = None
        if status == "ready" and eligible:
            winner = max(eligible, key=lambda asset: (labels[asset].score,
                                                      labels[asset].extreme, asset == "BTC"))
        for asset in COINS:
            p = labels.get(asset)
            info = ([p.available, p.longs, p.shorts, p.score, p.r24, p.extreme,
                     int(long_ok(p)), int(asset == winner)] if p else [None] * 8)
            yield [d, asset, status] + info


def save_json(name, value, compact=False):
    raw = (json.dumps(value, indent=None if compact else 2, sort_keys=True, allow_nan=False,
                      separators=(",", ":") if compact else None) + "\n").encode("ascii")
    destination = HERE / name
    if destination.exists():
        assert destination.read_bytes() == raw, f"A previous receipt differs: {name}"
    else:
        with destination.open("xb") as out:
            out.write(raw)
    return digest(raw)


def main():
    data, counts = get_prices()
    check = synthetic_signals()
    rows = list(calendar(data))
    assert len(rows) == 2 * (END-START) // PERIOD
    freq = Counter(row[2] for row in rows)
    assert freq["missing"] == 0
    assert all(row[3] == 8 and -8 <= row[6] <= 8 for row in rows if row[2] == "ready")
    evidence = {
        "independent_calendar_sha256": save_json("signals.json", rows, compact=True),
        "plan_sha256": PINNED_PLAN,
        "source_sha256": {k.name: v for k, v in CHECKS.items()},
        "script_sha256": digest(Path(__file__).read_bytes()),
        "sources": counts,
        "signal_tests": check,
        "rows_by_status": dict(freq),
        "calendar_columns": "decision symbol status slices long short score change24_pct extreme qualified selected".split(),
    }
    print(save_json("source_checks.json", evidence), evidence)


if __name__ == "__main__":
    main()
