"""Build a deterministic local spot-market tape from verified 5m archives."""
import csv, gzip, hashlib, io, json, re, zipfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import groupby
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "pip-eight-evidence" / "candles"
OUT = HERE / "output"
SYMBOLS = "SOLUSDC BONKUSDC JUPUSDC PYTHUSDC RAYUSDC ORCAUSDC WIFUSDC".split()
BAR_FIELDS = "t o h l c q n b".split()
QUAL_FIELDS = "symbol t status slots active_slots first_active last_active active_mask invalid_slots".split()
START, STOP = 1727740800, 1798156800  # 2024-10-01 .. 2026-12-25 UTC, exclusive stop
FIRST = {
    "SOLUSDC": START,
    "BONKUSDC": 1730419200, "JUPUSDC": 1730419200, "WIFUSDC": 1730419200,
    "RAYUSDC": 1732262400, "PYTHUSDC": 1733472000, "ORCAUSDC": 1733904000,
}
DECIMAL = re.compile(r"[0-9]{1,16}(?:\.[0-9]{1,10})?")


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextmanager
def gzip_csv(path, fields):
    with path.open("wb") as raw, gzip.GzipFile(
        filename="", fileobj=raw, mode="wb", compresslevel=6, mtime=0
    ) as compressed, io.TextIOWrapper(compressed, encoding="ascii", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(fields)
        yield writer


def parse(row, unit, start, stop):
    if not row or not row[0].isdigit():
        raise ValueError("Missing opening timestamp")
    t, sub = divmod(int(row[0]), unit)
    if sub or t % 300 or not start <= t < stop:
        raise ValueError(f"Off-grid or out-of-period opening timestamp {row[0]}")
    if len(row) != 12:
        return t, None, "field_count"
    if row[6] != str((t + 300) * unit - 1):
        return t, None, "close_timestamp"
    if not row[8].isdigit():
        return t, None, "trade_count"
    n = int(row[8])
    nums = row[1:6] + [row[7], row[9], row[10]]
    if not all(map(DECIMAL.fullmatch, nums)):
        return t, None, "decimal_format"
    o, h, l, c, v, q, bv, b = map(Decimal, nums)
    if not (0 < l <= min(o, c) <= max(o, c) <= h):
        return t, None, "price_range"
    if not (0 <= bv <= v and 0 <= b <= q):
        return t, None, "volume_range"
    if not n:
        return t, None, "inactive_mismatch" if v or q or h != l else ""
    if not v or not q:
        return t, None, "active_missing_volume"
    return t, (o, h, l, c, q, n, b), ""


def stream(symbol, sources):
    last = -1
    prev_stop = START
    for path in sorted(BASE.glob(f"{symbol}-5m-*.zip")):
        date = path.stem.split("-5m-")[1]
        monthly = len(date) == 7
        begin = datetime.strptime(date, "%Y-%m" if monthly else "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end = (begin + timedelta(days=32)).replace(day=1) if monthly else begin + timedelta(days=1)
        unit = 1000 if begin.year < 2025 else 1000000
        start, stop = int(begin.timestamp()), int(end.timestamp())
        if start < prev_stop or stop > STOP:
            raise ValueError(f"Unexpected period or overlap: {path}")
        prev_stop = stop
        checksum = path.with_suffix(".zip.CHECKSUM")
        actual = sha256(path)
        if checksum.read_text(encoding="ascii").split() != [actual, path.name]:
            raise ValueError(f"SHA-256 or filename mismatch in {checksum}")
        with zipfile.ZipFile(path) as z:
            member = path.with_suffix(".csv").name
            if z.namelist() != [member]:
                raise ValueError(f"Unexpected ZIP contents in {path}")
            first = None
            with z.open(member) as data, io.TextIOWrapper(data, encoding="ascii", newline="") as f:
                for i, row in enumerate(csv.reader(f, strict=True), 1):
                    slot = parse(row, unit, start, stop)
                    if slot[0] <= last:
                        raise ValueError(f"Duplicate or reversed slot {path} line {i}")
                    last = slot[0]
                    if first is None:
                        first = last
                    yield slot
            if first is None:
                raise ValueError(f"Empty input {path}")
        sources.append(dict(archive=path.name, sha256=actual, checksum_sha256=sha256(checksum),
            start=stamp(start), end_exclusive=stamp(stop), unit="ms" if unit==1000 else "us",
            rows=i, first_open=stamp(first), last_open=stamp(last)))


def aggregate(t, slots):
    active = [(tr, values) for tr, values, err in slots if values is not None]
    errors = sum(bool(r[2]) for r in slots)
    offsets = [(tr - t) // 60 for tr, values in active]
    mask = sum(1 << (i // 5) for i in offsets)
    if errors:
        status = "invalid"
    elif len(slots) != 12:
        status = "missing"
    elif not active:
        status = "inactive"
    else:
        status = "ok" if len(active) == 12 else "sparse"
    quality = (status, len(slots), len(active), offsets[0] if active else "",
               offsets[-1] if active else "", mask, errors)
    if status not in ("ok", "sparse"):
        return quality, None
    data = [values for tr, values in active]
    bar = (t, data[0][0], max(r[1] for r in data), min(r[2] for r in data),
           data[-1][3], sum(r[4] for r in data), sum(r[5] for r in data),
           sum(r[6] for r in data))
    return quality, [format(x, "f") if isinstance(x, Decimal) else x for x in bar]


def process(symbol, sources, writer, quality):
    counts, errors = Counter(), Counter()
    missing = inactive = first_late = last_early = rows = 0
    first_bar = last_bar = first_slot = None
    cursor = START
    stop = STOP if symbol == "SOLUSDC" else 1796083200
    for t, group in groupby(stream(symbol, sources), key=lambda slot: slot[0] // 3600 * 3600):
        if not FIRST[symbol] <= t < stop:
            raise ValueError(f"Unexpected observations outside frozen period for {symbol}")
        while cursor < t:
            kind = "before_start" if cursor < FIRST[symbol] else "missing"
            counts[kind] += 1
            if kind == "missing":
                missing += 12
            quality.writerow((symbol, cursor, kind, 0, 0, "", "", 0, 0))
            cursor += 3600
        slots = list(group)
        if first_slot is None:
            first_slot = slots[0][0]
        last_slot = slots[-1][0]
        rows += len(slots)
        q, bar = aggregate(t, slots)
        counts[q[0]] += 1
        missing += 12 - len(slots)
        inactive += q[1] - q[2] - q[-1]
        errors.update(r[2] for r in slots if r[2])
        quality.writerow((symbol, t, *q))
        if bar is not None:
            if first_bar is None:
                first_bar = t
            last_bar = t
            first_late += q[3] > 0
            last_early += q[4] < 55
            writer.writerow(bar)
        cursor += 3600
    while cursor < STOP:
        kind = "after_end" if cursor >= stop else "missing"
        counts[kind] += 1
        if kind == "missing":
            missing += 12
        quality.writerow((symbol, cursor, kind, 0, 0, "", "", 0, 0))
        cursor += 3600
    kept = counts["ok"] + counts["sparse"]
    if not kept or sum(counts.values()) != (STOP - START) // 3600:
        raise ValueError(f"Hour count mismatch or empty tape for {symbol}")
    keys = ("before_start", "ok", "sparse", "missing", "invalid", "inactive", "after_end")
    return dict(first_source_slot=stamp(first_slot), last_source_slot=stamp(last_slot),
                first_hour=stamp(first_bar), last_hour=stamp(last_bar), rows_5m=rows,
                missing_5m=missing, inactive_5m=inactive, invalid_5m=sum(errors.values()),
                invalid_reasons=dict(errors), retained_hours=kept,
                excluded_in_window=sum(counts[k] for k in ("missing", "inactive", "invalid")),
                hours={k: counts[k] for k in keys}, late_open_hours=first_late,
                early_close_hours=last_early)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary = dict(start=stamp(START), end_exclusive=stamp(STOP), symbols={})
    staging = OUT / "pending"
    staging.mkdir(exist_ok=True)
    names = ["quality.csv.gz", "sources.csv", "summary.json"]
    sources = []
    with gzip_csv(staging / names[0], QUAL_FIELDS) as quality:
        for symbol in SYMBOLS:
            name = f"{symbol}.csv.gz"
            names.append(name)
            prior = len(sources)
            with gzip_csv(staging / name, BAR_FIELDS) as bars:
                details = process(symbol, sources, bars, quality)
            details["sha256"] = sha256(staging / name)
            details["archives"] = len(sources) - prior
            summary["symbols"][symbol] = details
            print(symbol, details["retained_hours"], details["hours"], details["invalid_reasons"], flush=True)
    with (staging / "sources.csv").open("w", encoding="ascii", newline="") as f:
        w = csv.DictWriter(f, list(sources[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(sources)
    summary.update(archives=len(sources), sources_sha256=sha256(staging / "sources.csv"),
                   quality_sha256=sha256(staging / "quality.csv.gz"))
    (staging / "summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                           encoding="ascii", newline="\n")
    (staging / "SHA256SUMS").write_text(
        "".join(f"{sha256(staging / n)}  {n}\n" for n in sorted(names)),
        encoding="ascii", newline="\n")
    for n in names + ["SHA256SUMS"]:
        (staging / n).replace(OUT / n)
    staging.rmdir()


if __name__ == "__main__":
    main()
