"""Verify local public Binance inputs only. Run under Python 3.12 -B."""
import calendar
import csv
import hashlib
import io
import json
import math
import struct
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
ARCH = LAB.parent / "pip-leap" / "architecture"
BTC = LAB.parent / "pip-eight-evidence" / "macro-archive"
MAJORS = LAB / "inputs" / "majors"
SYMBOLS = [s + "USDT" for s in "BNB BTC ETH SOL TAO XRP ZEC".split()]
BAR = struct.Struct("<7d")
H = 3600
PROTOCOL = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"


def stamp(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def label(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%d %HZ")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_month(binary, record, symbol, year, month):
    ym = f"{year}-{month:02d}"
    name = f"{symbol}-1h-{ym}.zip"
    path = (BTC if symbol == "BTCUSDT" else ARCH / "archive") / name
    expected = calendar.monthrange(year, month)[1] * 24
    assert record["file"] == name and record["hours"] == record["bars"] == expected
    assert record["url"] == f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/1h/{name}"
    assert not record["inactive"] and record["sha256"] == digest(path)
    assert path.with_suffix(".zip.CHECKSUM").read_text("ascii").split() == [record["sha256"], name]
    unit = 1000 if year == 2024 else 1_000_000
    start = stamp(ym + "-01")
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == [path.stem + ".csv"]
        assert archive.infolist()[0].file_size <= 350_000
        with archive.open(archive.namelist()[0]) as source:
            rows = csv.reader(io.TextIOWrapper(source, encoding="ascii"))
            for i in range(expected):
                row = next(rows)
                at = start + H * i
                assert len(row) == 12 and int(row[0]) == at * unit, (name, i)
                assert int(row[6]) == (at + H) * unit - 1, (name, i)
                values = [float(row[j]) for j in (1, 2, 3, 4, 5, 7, 9, 10)]
                assert all(map(math.isfinite, values)), (name, i)
                o, h, low, c, v, quote, bv, bq = values
                count = int(row[8])
                assert 0 < low <= min(o, c) <= max(o, c) <= h
                assert min(v, quote, count) > 0 and 0 <= bv <= v and 0 <= bq <= quote
                assert .999 * low * v <= quote <= 1.001 * h * v
                assert binary.read(BAR.size) == BAR.pack(o, h, low, c, quote, count, bq), (name, i)
            assert next(rows, None) is None
    return expected


def run():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    protocol = LAB / "protocol.json"
    assert digest(protocol) == PROTOCOL
    plan = json.loads(protocol.read_text("utf-8"))["data"]
    for name in ("tape.py", "features.py"):
        assert digest(LAB / "engine" / name) == plan["rules"][name]
    assert digest(LAB / "Study.md") == plan["spec"]
    for ext in ("json", "bin", "jsonl"):
        assert digest(MAJORS.with_suffix("." + ext)) == plan["sources"]["majors"][ext]
    meta = json.loads(MAJORS.with_suffix(".json").read_text("ascii"))
    assert meta["symbols"] == SYMBOLS and meta["group"] == "majors"
    assert meta["bar"] == "open high low close quote count takerQuote"
    manifest = ARCH / "manifest.json"
    assert digest(manifest) == meta["source"]
    entries = json.loads(manifest.read_text("utf-8"))["sources"]
    records = {(r["symbol"], r["month"]): r for r in entries}
    assert len(records) == len(entries) == 175
    begin, end, cut, limit = map(stamp, ("2024-07-01", "2026-08-01", "2025-07-25", "2026-12-28"))
    assert (begin, end) == (meta["start"], meta["end"])
    hours = (end - begin) // H
    assert hours == meta["hours"]
    total = 0
    with MAJORS.with_suffix(".bin").open("rb") as binary:
        for symbol in SYMBOLS:
            count = 0
            for offset in range(25):
                year, month = divmod(2024 * 12 + 6 + offset, 12)
                row = records[symbol, f"{year}-{month + 1:02d}"]
                count += check_month(binary, row, symbol, year, month + 1)
            assert count == hours
            total += count
        assert not binary.read(1)
    grid = range(168, hours, 6)
    with MAJORS.with_suffix(".jsonl").open("r", encoding="ascii") as features:
        for i in grid:
            index, _, data = json.loads(next(features))
            assert index == i and len(data) == 7
        assert not features.read(1)
    spans = []
    for left, right, desired in [(begin, cut, cut), (cut, end, limit)]:
        length = (right - left) // H
        spans.append(dict(first=label(left), last=label(right-H), hours=length,
                          requested_hours=(desired-left)//H, missing_hours=(desired-right)//H,
                          complete_168h_windows=length-167, first_review_after_168h=label(left+168*H),
                          six_hour_grid_after_168h=len(range(168, length, 6))))
    return dict(symbols=SYMBOLS, archives=len(records), hours_each=hours, matched_bars=total,
                first=label(begin), last=label(end-H), internal_gaps_each=0,
                feature_rows=len(grid), common_spans=spans,
                absent_tail=[label(end), label(limit-H)])


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
