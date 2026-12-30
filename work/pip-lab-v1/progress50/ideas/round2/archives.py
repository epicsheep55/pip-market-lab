"""Local public spot prices only. No candidate code, outcomes, fills or network."""
import csv
import hashlib
import io
import json
import sys
import zipfile
from calendar import monthrange
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path


ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
ARCH = LAB.parent / "pip-leap" / "architecture"
MACRO = LAB.parent / "pip-eight-evidence" / "macro-archive"
LATE = LAB / "later_archive"
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
H = 3600
if not __debug__ or sys.version_info[:2] != (3, 12):
    raise RuntimeError("Use Python 3.12 with assertions enabled")


def utc(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())


def verified(path, pin):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pin, path.name
    return raw


def read_index():
    prior = json.loads(verified(ARCH / "manifest.json",
        "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078"))
    later = json.loads(verified(LATE / "Manifest.json",
        "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6"))
    assert len(prior["sources"]) == 175 and len(later["sources"]) == 28
    assert later["complete"] and later["error"] is None
    index = {(r["symbol"], r["month"]): r for r in prior["sources"] + later["sources"]}
    assert len(index) == 203
    return index


def binance(ticker):
    """Yield the complete series in UTC seconds, then original decimal O/H/L/C."""
    assert ticker in SYMBOLS
    symbol = ticker + "USDT"
    index = read_index()
    expected = utc("2024-07-01")
    for m in range(29):
        year, zero_month = divmod(2024 * 12 + 6 + m, 12)
        month = zero_month + 1
        ym = f"{year}-{month:02}"
        record = index[symbol, ym]
        filename = f"{symbol}-1h-{ym}.zip"
        assert record["file"] == filename
        assert record["hours"] == record["bars"] == monthrange(year, month)[1] * 24
        assert not record["inactive"] and not record.get("missing", 0)
        base = (MACRO if ticker == "BTC" else ARCH / "archive") if m < 25 else LATE
        raw = verified(base / filename, record["sha256"])
        side = base / (filename + ".CHECKSUM")
        assert side.read_text(encoding="ascii").split() == [record["sha256"], filename]
        if m >= 25:
            verified(side, record["checksum_sha256"])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            member, = z.infolist()
            assert member.filename == filename[:-4] + ".csv" and 0 < member.file_size <= 350_000
            rows = csv.reader(io.StringIO(z.read(member).decode("ascii")), strict=True)
            scale = 1_000 if year == 2024 else 1_000_000
            for _ in range(record["hours"]):
                r = next(rows)
                assert len(r) == 12 and int(r[0]) == expected * scale
                assert int(r[6]) == (expected + H) * scale - 1
                o, h, low, c = map(D, r[1:5])
                assert 0 < low <= min(o, c) <= max(o, c) <= h
                assert min(D(r[5]), D(r[7]), int(r[8])) > 0
                yield expected, o, h, low, c
                expected += H
            assert next(rows, None) is None
    assert expected == utc("2026-12-01")


def kucoin(ticker):
    assert ticker in SYMBOLS
    source = json.loads(verified(LAB / "teams/quantity_hold/Source.json",
        "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e"))
    raw = verified(LAB / "venue_public" / (ticker + ".csv"), source["sha256"][ticker])
    rows = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    assert next(rows) == "epoch open high low close volume turnover".split()
    for t in range(utc("2025-07-25"), utc("2026-12-28"), H):
        r = next(rows)
        assert len(r) == 7 and int(r[0]) == t
        o, h, low, c, v, q = map(D, r[1:])
        assert 0 < low <= min(o, c) <= max(o, c) <= h and min(v, q) > 0
        yield t, o, h, low, c
    assert next(rows, None) is None


def calendar(start, end):
    left, right = utc(start), utc(end)
    reviews = range(left, right, 6 * H)
    return dict(first=start, end_exclusive=end, start_epoch=left, end_epoch=right,
                history_epoch=left - 168 * H, days=(right-left)//(24*H),
                reviews=len(reviews), full_exit_fits=sum(t+25*H < right for t in reviews))


def audit():
    windows = {"earlier": calendar("2024-07-08", "2025-07-25"),
               "matched": calendar("2025-08-01", "2026-12-01"),
               "matched_restart": calendar("2026-08-01", "2026-12-01")}
    assert windows["earlier"]["end_epoch"] == windows["matched"]["history_epoch"]
    freeze = json.loads(verified(LAB / "progress50/Freeze.json",
        "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2"))
    names = ("robustness/omit_jump", "costs/impulse")
    for name in names:
        verified(LAB / "progress50" / name / "rule.py", freeze["rules"][name])
    coverage = {}
    cut = utc("2025-07-25")
    for ticker in SYMBOLS:
        stream = kucoin(ticker)
        prior = overlap = different = decimals = 0
        for t, o, h, low, c in binance(ticker):
            decimals += sum(D(str(float(p))) == p for p in (o, h, low, c))
            if t < cut:
                prior += 1
                continue
            q = next(stream)
            assert q[0] == t
            overlap += 1
            different += c != q[4]
        tail = sum(1 for _ in stream)
        assert (prior, overlap, tail) == (9336, 11856, 648) and different > 0
        coverage[ticker] = dict(earlier=prior, paired=overlap, different_close=different,
                                kucoin_tail=tail, binance_exact_decimal_roundtrip=decimals)
    return dict(coverage=coverage, calendars=windows, archives=len(read_index()),
                rule_hashes={key: freeze["rules"][key] for key in names})


if __name__ == "__main__":
    report = audit()
    path = ROOT / "Coverage.json"
    if sys.argv[1:] == ["--record"]:
        with path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
    if path.exists():
        assert json.loads(path.read_bytes()) == report
    print(json.dumps(report, indent=2))
