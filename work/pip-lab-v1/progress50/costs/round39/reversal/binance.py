"""Pinned Binance closes only. No price data is read until load(lab)."""
import calendar
import csv
import hashlib
import io
import json
import math
import struct
import zipfile
from decimal import Decimal


def _month(year, month):
    return calendar.timegm((year, month, 1, 0, 0, 0))


HOUR = 3600
BASE, START, JOIN, END = _month(2024, 7), _month(2025, 8), _month(2026, 8), _month(2026, 12)
DECISIONS = range(START, END, 6 * HOUR)
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
# teams/net_hold/data.py old_records: symbol-major <7d, fourth double is close.
RECORD = struct.Struct("<24xd24x")
# The first three pins follow progress50/transfer/history.py. The fourth binds
# the prior ZIP inventory, independently cross-checked against the manifest.
PINS = {
    "inputs/majors.json": "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32",
    "inputs/majors.bin": "7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614",
    "later_archive/Manifest.json": "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6",
    "progress50/transfer/Receipt.json": "4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(path, pin, limit=8_000_000):
    _require(path.resolve() == path and path.is_file() and 0 < path.stat().st_size <= limit,
             "Unexpected archive path or size")
    data = path.read_bytes()
    _require(hashlib.sha256(data).hexdigest() == pin, "Changed archive input: " + path.name)
    return data


def _insert(out, label, close):
    _require(math.isfinite(close) and close > 0, "Unavailable close")
    decision = label + HOUR
    if decision in DECISIONS:
        _require(decision not in out, "Overlapping closes")
        # Preserve the historical float -> shortest string -> Decimal path on both feeds.
        out[decision] = Decimal(str(close))


def _binary(out, blob, offset, first, stop):
    # The final old candle is labelled one hour before JOIN and supplies JOIN.
    for label in range(first, stop, HOUR):
        close, = RECORD.unpack_from(blob, offset)
        _insert(out, label, close)
        offset += RECORD.size


def _csv(out, text, first, stop):
    expected = first
    for row in csv.reader(io.StringIO(text), strict=True):
        _require(expected < stop and len(row) == 12 and int(row[0]) == expected * 1_000_000
                 and int(row[6]) == (expected + HOUR) * 1_000_000 - 1, "Wrong archive hour")
        _insert(out, expected, float(Decimal(row[4])))
        expected += HOUR
    _require(expected == stop, "Truncated archive month")


def _month_text(folder, name, record, pin):
    _require(record["sha256"] == pin, "Archive inventories disagree")
    raw = _read(folder / name, pin, 250_000)
    side = _read(folder / (name + ".CHECKSUM"), record["checksum_sha256"], 256)
    _require(side.decode("ascii").split() == [pin, name], "Mismatched checksum")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        _require(archive.namelist() == [name[:-4] + ".csv"], "Unexpected archive member")
        item, = archive.infolist()
        _require(0 < item.file_size <= 350_000 and not (item.flag_bits & 1)
                 and item.compress_type in (0, 8), "Invalid CSV member")
        return archive.read(item).decode("ascii")


def load(lab):
    lab = lab.resolve()
    meta, manifest, receipt = (json.loads(_read(lab / name, PINS[name])) for name in
                              ("inputs/majors.json", "later_archive/Manifest.json",
                               "progress50/transfer/Receipt.json"))
    saved = receipt["extra_archive"]
    pins = saved["zip"]
    pairs = [symbol + "USDT" for symbol in SYMBOLS]
    hours = (JOIN - BASE) // HOUR
    _require(meta["symbols"] == saved["symbols"] == pairs and meta["sha"] == PINS["inputs/majors.bin"]
             and meta["start"] == saved["first"] == BASE and meta["end"] == JOIN
             and meta["hours"] == hours and meta["bar"] == "open high low close quote count takerQuote",
             "Original layout mismatch")
    records = {r["file"]: r for r in manifest["sources"]}
    names = {f"{pair}-1h-2026-{m:02d}.zip" for pair in pairs for m in range(8, 12)}
    _require(manifest["complete"] is True and manifest["hours"] == saved["later_bars"] == 20_496
             and saved["end_exclusive"] == END and saved["missing_bars"] == 0
             and len(manifest["sources"]) == saved["checked_later_pairs"] == 28
             and records.keys() == names == pins.keys(), "Incomplete archive inventory")
    blob = _read(lab / "inputs/majors.bin", PINS["inputs/majors.bin"])
    _require(len(blob) == len(pairs) * hours * RECORD.size, "Incorrect original length")
    result = {s: {} for s in SYMBOLS}
    for index, (symbol, pair) in enumerate(zip(SYMBOLS, pairs, strict=True)):
        out = result[symbol]
        first = START - HOUR
        offset = (index * hours + (first - BASE) // HOUR) * RECORD.size
        _binary(out, blob, offset, first, JOIN)
        for m in range(8, 12):
            start, stop = _month(2026, m), _month(2026, m + 1)
            name = f"{pair}-1h-2026-{m:02d}.zip"
            record = records[name]
            _require(record["symbol"] == pair and record["month"] == f"2026-{m:02d}"
                     and record["missing"] == record["inactive"] == 0
                     and record["bars"] == record["hours"] == (stop - start) // HOUR,
                     "Incomplete archive month")
            text = _month_text(lab / "later_archive", name, record, pins[name])
            _csv(out, text, start, stop)
        _require(len(out) == 1_948 and tuple(out) == tuple(DECISIONS), "Incomplete decision clock")
    return result


def tests():
    # Only invented bars, including a wrong adjacent symbol and distinct OHLC fields.
    out = {}
    fake = b"".join(struct.pack("<7d", 3, 7, 1, close, 10, 5, 9) for close in (4, 2.375))
    _binary(out, fake, 56, JOIN - HOUR, JOIN)
    assert out == {JOIN: Decimal("2.375")}

    def row(t, close):
        return f"{t*1_000_000},1,9,1,{close},1,{(t+HOUR)*1_000_000-1},1,1,1,1,0\n"

    lines = [row(JOIN + i * HOUR, "1.20000000" if i == 5 else "8") for i in range(6)]
    _csv(out, "".join(lines), JOIN, JOIN + 6 * HOUR)
    assert out[JOIN + 6 * HOUR].as_tuple() == Decimal("1.2").as_tuple()
    assert list(out) == [JOIN, JOIN + 6 * HOUR]
    edges = {}
    for d in (START - 6 * HOUR, START, END - 6 * HOUR, END):
        _insert(edges, d - HOUR, 1.25)
    assert list(edges) == [START, END - 6 * HOUR]
    assert len(DECISIONS) == 1_948
    count = 5
    for bad in (lines[:-1], lines[1:], lines[:3] + lines[4:], lines[:2] + lines[1:],
                lines + [row(JOIN + 6 * HOUR, "1")], lines[:-1] + [row(JOIN + 5 * HOUR, "0")],
                lines[:-1] + [row(JOIN + 5 * HOUR, "NaN")]):
        try:
            _csv({}, "".join(bad), JOIN, JOIN + 6 * HOUR)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Corrupt synthetic month accepted")
    try:
        _insert(out, JOIN - HOUR, 9.0)
    except ValueError:
        return count + 1
    raise AssertionError("Overlapping old and new decisions accepted")
