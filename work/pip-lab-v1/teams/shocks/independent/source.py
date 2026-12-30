"""Independent offline decoder for PIP-210. No network, account, or trading interfaces."""
from __future__ import annotations

from calendar import monthrange
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from struct import pack
from typing import NamedTuple
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
ORIGINAL = LAB.parent / "pip-leap/architecture"
MACRO = LAB.parent / "pip-eight-evidence/macro-archive"
EXTENSION = LAB / "later_archive"
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
ORIGINAL_SHA = "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078"
EXT_SHA = "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6"
BIN_SHA = "7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614"
SCALE = 100_000_000


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def bounded(path, size):
    need(path.resolve() == path and path.is_file() and 0 < path.stat().st_size <= size, path.name)
    return path.read_bytes()


def hour(ym):
    return int(datetime.fromisoformat(ym + "-01").replace(tzinfo=UTC).timestamp() // 3600)


def label(h, fmt="%Y-%m-%dT%H:00:00Z"):
    return datetime.fromtimestamp(h * 3600, UTC).strftime(fmt)


def fixed(value):
    scaled = Decimal(value) * SCALE
    need(scaled == int(scaled), "unrepresentable at 8 decimals")
    return int(scaled)


class Bar(NamedTuple):
    op: int
    hi: int
    lo: int
    cl: int
    quote: int
    count: int
    buyer: int

    def old_bytes(self):
        return pack("<7d", self.op / SCALE, self.hi / SCALE, self.lo / SCALE,
                    self.cl / SCALE, self.quote / SCALE, self.count, self.buyer / SCALE)


def decode(line, h, unit):
    fields = line.split(",")
    need(len(fields) == 12 and all(re.fullmatch(r"[0-9]{1,25}(?:\.[0-9]{1,14})?", v)
                                   for v in fields), "invalid CSV row")
    need(int(fields[0]) == h * 3600 * unit and int(fields[6]) + 1 == (h + 1) * 3600 * unit,
         "UTC hour or resolution")
    op, hi, lo, cl, amount, quote, basebuy, buy = (fixed(fields[i]) for i in (1, 2, 3, 4, 5, 7, 9, 10))
    count = int(fields[8])
    need(0 < lo <= min(op, cl) <= max(op, cl) <= hi and min(count, amount, quote) > 0, "invalid candle")
    need(0 <= basebuy <= amount and 0 <= buy <= quote, "unfunded buyer share")
    need(999 * lo * amount <= quote * SCALE * 1000 <= 1001 * hi * amount,
         "quote volume outside trade range")
    for base, value in ((basebuy, buy), (amount - basebuy, quote - buy)):
        need(999 * lo * (base - 1) <= (value + 1) * SCALE * 1000 and
             (value - 1) * SCALE * 1000 <= 1001 * hi * (base + 1), "split volume outside trade range")
    return Bar(op, hi, lo, cl, quote, count, buy)


def archive(price_zip, sidecar, name, start, hours, scale, listed_hash):
    need(0 < len(price_zip) <= 250000 and 0 < len(sidecar) <= 256 and
         digest(price_zip) == listed_hash and sidecar.decode("ascii").split() == [listed_hash, name],
         "source checksum or length")
    member = name[:-4] + ".csv"
    with ZipFile(BytesIO(price_zip)) as container:
        need(container.namelist() == [member], "unexpected ZIP member")
        f = container.getinfo(member)
        need(0 < f.file_size <= 350000 and f.compress_type in {0, 8} and not f.flag_bits & 1,
             "unexpected ZIP encoding")
        lines = container.read(member).decode("ascii").splitlines()
    need(len(lines) == hours, "missing or extra UTC hour")
    return [decode(line, start + offset, scale) for offset, line in enumerate(lines)]


def source_data():
    first = bounded(ORIGINAL / "manifest.json", 150000)
    last = bounded(EXTENSION / "Manifest.json", 100000)
    need((digest(first), digest(last)) == (ORIGINAL_SHA, EXT_SHA), "manifests changed")
    previous, later = json.loads(first)["sources"], json.loads(last)
    need(later["complete"] and later["error"] is None and later["hours"] == 20496, "extension incomplete")
    records = previous + later["sources"]
    index = {x["file"]: x for x in records}
    need(len(previous) == 175 and len(records) == len(index) == 203, "manifest coverage")
    early = bounded(LAB / "inputs/majors.bin", 8000000)
    need(digest(early) == BIN_SHA, "old price tape changed")
    old = bytearray()
    material = {}
    checked = []
    for symbol in NAMES:
        book = {}
        for offset in range(29):
            y, m = divmod(6 + offset, 12)
            y, m = y + 2024, m + 1
            month = f"{y}-{m:02d}"
            file = f"{symbol}USDT-1h-{month}.zip"
            meta = index[file]
            folder = EXTENSION if offset >= 25 else (MACRO if symbol == "BTC" else ORIGINAL / "archive")
            data = bounded(folder / file, 250000)
            checksum = bounded(folder / (file + ".CHECKSUM"), 256)
            n = 24 * monthrange(y, m)[1]
            need(meta["symbol"] == symbol + "USDT" and meta["month"] == month and
                 meta["bars"] == meta["hours"] == n and not meta["inactive"] and not meta.get("missing"),
                 "manifest dates / activity")
            if offset >= 25:
                need(meta["checksum_sha256"] == digest(checksum), "later sidecar changed")
            begin = hour(month)
            bars = archive(data, checksum, file, begin, n, 1000 if y == 2024 else 1000000, meta["sha256"])
            for stamp, bar in enumerate(bars, begin):
                book[stamp] = bar
                if offset < 25:
                    old.extend(bar.old_bytes())
            checked.append({"file": file, "sha256": digest(data), "sidecar": digest(checksum), "hours": n})
        need(list(book) == list(range(hour("2024-07"), hour("2026-12"))), "discontinuous series")
        material[symbol] = book
    need(old == early, "old hourly observations disagree with source data")
    return material, dict(archives=checked, hours=sum(len(b) for b in material.values()),
                          old_rows=len(early) // 56, rebuilt_old_sha256=digest(old), missing=0)
