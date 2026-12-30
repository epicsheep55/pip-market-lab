"""Offline reader for the six complete, common hourly spot series. No fill logic."""
import argparse
import calendar
import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple


HERE = Path(__file__).resolve().parent
SOURCE = "../../../../pip-leap/architecture/archive"
ARCHIVE = (HERE / SOURCE).resolve()
MANIFEST = HERE / "manifest.json"
SYMBOLS = ("BNBUSDT", "ETHUSDT", "SOLUSDT", "TAOUSDT", "XRPUSDT", "ZECUSDT")
MONTHS = tuple((y, m) for y in range(2024, 2027) for m in range(1, 13)
               if (2024, 7) <= (y, m) <= (2026, 7))
START = int(datetime(2024, 7, 1, tzinfo=UTC).timestamp())
END = int(datetime(2026, 8, 1, tzinfo=UTC).timestamp())
NUMBER = re.compile(r"[0-9]{1,16}(?:\.[0-9]{1,12})?")


class Bar(NamedTuple):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote: float = 0.0


def _require(ok, context):
    if not ok:
        raise ValueError(context)


def _month(symbol, year, month, raw, sidecar):
    """Fail on any missing, duplicated, out-of-order or inactive hour."""
    stem = f"{symbol}-1h-{year:04}-{month:02}"
    digest = hashlib.sha256(raw).hexdigest()
    _require(sidecar.decode("ascii").split() == [digest, stem + ".zip"],
             f"{stem} checksum or filename mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        _require(z.namelist() == [stem + ".csv"], f"{stem} unexpected ZIP member")
        member = z.infolist()[0]
        _require(member.file_size < 350_000 and not member.flag_bits & 1,
                 f"{stem} invalid ZIP member")
        decoded = z.read(member).decode("ascii")
    unit = 1_000 if year == 2024 else 1_000_000
    start = int(datetime(year, month, 1, tzinfo=UTC).timestamp())
    hours = 24 * calendar.monthrange(year, month)[1]
    bars = []
    for i, row in enumerate(csv.reader(io.StringIO(decoded), strict=True)):
        label = f"{stem} row {i + 1}"
        _require(len(row) == 12 and all(NUMBER.fullmatch(x) for x in row)
                 and row[11] == "0", f"{label} invalid fields")
        t = start + i * 3600
        _require(row[0] == str(t * unit) and row[6] == str((t + 3600) * unit - 1),
                 f"{label} timestamp or unit mismatch")
        o, h, l, c, v, q, buy, buyq = (Decimal(row[j]) for j in (1, 2, 3, 4, 5, 7, 9, 10))
        _require(0 < l <= min(o, c) <= max(o, c) <= h, f"{label} invalid OHLC")
        _require(v > 0 and q > 0 and row[8].isdigit() and int(row[8]) > 0,
                 f"{label} inactive hour")
        _require(0 <= buy <= v and 0 <= buyq <= q and v*l <= q <= v*h,
                 f"{label} inconsistent volume")
        bars.append(Bar(t, *map(float, (o, h, l, c, v, q))))
    _require(len(bars) == hours, f"{stem} incomplete month")
    return bars, digest


def _read():
    series = {symbol: [] for symbol in SYMBOLS}
    hashes = {}
    for symbol, bars in series.items():
        for year, month in MONTHS:
            file = ARCHIVE / f"{symbol}-1h-{year:04}-{month:02}.zip"
            sidecar = file.with_name(file.name + ".CHECKSUM")
            _require(0 < file.stat().st_size < 250_000 and 0 < sidecar.stat().st_size <= 256,
                     f"{file.name} invalid file size")
            rows, hashes[file.name] = _month(symbol, year, month, file.read_bytes(),
                                             sidecar.read_bytes())
            bars.extend(rows)
        _require(len(bars) == (END - START) // 3600 and
                 all(bar.ts == START + 3600*i for i, bar in enumerate(bars)),
                 f"{symbol} missing hours")
    manifest = {
        "archive_relative_to_manifest": SOURCE,
        "start_inclusive_utc": datetime.fromtimestamp(START, UTC).isoformat(),
        "end_exclusive_utc": datetime.fromtimestamp(END, UTC).isoformat(),
        "source_timestamp_units": {"2024": "ms", "2025-2026": "us"},
        "returned_timestamp_unit": "s",
        "bars_by_symbol": {s: len(rows) for s, rows in series.items()},
        "bars_total": sum(map(len, series.values())),
        "missing_or_inactive_hours": 0,
        "interpolated_hours": 0,
        "archives": len(hashes),
        "sha256": hashes,
    }
    return series, manifest


def load() -> dict[str, list[Bar]]:
    """Verify archives against their sidecars and the recorded local manifest."""
    series, actual = _read()
    _require(actual == json.loads(MANIFEST.read_text(encoding="utf-8")),
             "Archive set differs from the recorded simulation manifest")
    return series


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="create a new manifest once")
    if parser.parse_args().record:
        bars, report = _read()
        with MANIFEST.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    else:
        bars = load()
    print(f"{len(SYMBOLS) * len(MONTHS)} verified ZIPs, {sum(map(len, bars.values()))} "
          "hours across six markets, no gaps or inactive hours")
