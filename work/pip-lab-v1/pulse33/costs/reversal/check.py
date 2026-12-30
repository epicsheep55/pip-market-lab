"""Local-only verification. Prices stay in memory, stdout has aggregates only."""

import csv
from datetime import date
from hashlib import sha256
from math import isfinite
from pathlib import Path
import sys


ARCHIVE = Path(__file__).resolve().parents[3] / "multi_asset"
PINS = {
    "Daily.parquet": "89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b",
    "Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
}
FIRST, LAST = "2014-12-31", "2026-07-17"
OMIT = "2026-05-25"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _load():
    for name, pin in PINS.items():
        require(sha256((ARCHIVE / name).read_bytes()).hexdigest() == pin, "input changed")
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    with (ARCHIVE / "Adjusted.csv").open(encoding="ascii", newline="") as stream:
        calendar = [(r["Date"], float(r["SPY"])) for r in csv.DictReader(stream)]
    require(len(calendar) == 2902 and calendar[0][0] == FIRST and calendar[-1][0] == LAST,
            "calendar coverage")
    sys.path.insert(0, str(ARCHIVE / "vendor"))
    try:
        import pyarrow
        import pyarrow.parquet as pq
    finally:
        sys.path.pop(0)
    require(pyarrow.__version__ == "20.0.0" and
            Path(pyarrow.__file__).resolve().is_relative_to(ARCHIVE / "vendor"), "reader")
    with pq.ParquetFile(ARCHIVE / "Daily.parquet") as source:
        dataset = source.read(columns=["Date", "VNQ", "SPY"], use_threads=False)
    require(dataset.column_names == ["Date", "VNQ", "SPY"], "fields")
    rows = []
    for stamp, vnq, spy in zip(*(c.to_pylist() for c in dataset.columns), strict=True):
        day = stamp.date().isoformat()
        if FIRST <= day <= LAST:
            rows.append((day, vnq, spy))
    return rows, calendar


def _months(rows, calendar):
    i, excluded, monthly = 0, 0, {}
    previous = ""
    for day, vnq, spy in rows:
        require(day > previous, "duplicate or disordered date")
        previous = day
        if day == OMIT:
            require(vnq is None and spy is None, "priced closure")
            excluded += 1
            continue
        require(i < len(calendar) and calendar[i][0] == day, "unexpected date")
        require(all(type(v) is float and isfinite(v) and v > 0 for v in (vnq, spy)),
                "missing or invalid mark")
        require(spy == calendar[i][1], "SPY mismatch")
        i += 1
        if day <= "2026-06-30":
            monthly[day[:7]] = (day, repr(vnq))
    require(i == len(calendar) and excluded == 1, "incomplete history")
    expected = [date(2014 + n // 12, n % 12 + 1, 1).isoformat()[:7] for n in range(11, 150)]
    require(list(monthly) == expected, "month gap")
    marks = list(monthly.values())
    require(marks[0][0] == FIRST and marks[-1][0] == "2026-06-30", "monthly endpoints")
    return marks


def read_marks():
    rows, calendar = _load()
    marks = _months(rows, calendar)
    end = next(i for i, r in enumerate(rows) if r[0] == "2026-06-30")
    closed = next(i for i, r in enumerate(rows) if r[0] == OMIT)
    for i, bad in (
        (end, ("2026-06-29", *rows[end][1:])),
        (end, ("2026-06-30", None, rows[end][2])),
        (closed, (OMIT, rows[closed - 1][1], None)),
    ):
        changed = rows.copy()
        changed[i] = bad
        try:
            _months(changed, calendar)
        except ValueError:
            continue
        raise AssertionError("corrupted sample accepted")
    return marks


def fingerprint(marks):
    return sha256("".join(f"{d},{v}\n" for d, v in marks).encode("ascii")).hexdigest()


if __name__ == "__main__":
    sample = read_marks()
    print(len(sample), fingerprint(sample))
