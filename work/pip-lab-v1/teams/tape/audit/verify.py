"""Independent, streaming replay for this archived snapshot (Python 3.12+)."""

from datetime import datetime
from decimal import Decimal, getcontext
import gzip
from hashlib import file_digest
from itertools import batched
import json
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[3] / "pip-eight-evidence" / "candles"
OUTPUT = HERE.parent / "output"
# Independent inventory of the frozen five-minute input, exclusive stop.
WINDOWS = {
    "SOLUSDC": ("2024-10-01T00Z", "2026-12-25T00Z"),
    "BONKUSDC": ("2024-11-01T00Z", "2026-12-01T00Z"),
    "JUPUSDC": ("2024-11-01T00Z", "2026-12-01T00Z"),
    "PYTHUSDC": ("2024-12-06T08Z", "2026-12-01T00Z"),
    "RAYUSDC": ("2024-11-22T08Z", "2026-12-01T00Z"),
    "ORCAUSDC": ("2024-12-11T08Z", "2026-12-01T00Z"),
    "WIFUSDC": ("2024-11-01T00Z", "2026-12-01T00Z"),
}
getcontext().prec = 60


def check(condition, details):
    if not condition:
        raise ValueError(details)


def sha256(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def read_rows(files):
    for archive in files:
        checksum = archive.with_suffix(".zip.CHECKSUM").read_text("ascii").split()
        check(checksum == [sha256(archive), archive.name], archive)
        with ZipFile(archive) as bundle:
            member = archive.stem + ".csv"
            check(bundle.namelist() == [member], archive)
            with bundle.open(member) as f:
                for line in f:
                    yield line.decode("ascii").rstrip("\r\n").split(",")


def replay(symbol):
    files = sorted(ARCHIVE.glob(symbol + "-5m-*.zip"))
    start, stop = (int(datetime.fromisoformat(x).timestamp()) for x in WINDOWS[symbol])
    target = OUTPUT / (symbol + ".csv.gz")
    before = sha256(target)
    included = empty = partial = late_open = early_close = stale_open_diff = 0
    t = start
    with gzip.open(target, "rt", encoding="ascii") as actual:
        check(actual.readline().rstrip("\r\n") == "t,o,h,l,c,q,n,b", target)
        for hour in batched(read_rows(files), 12):
            check(t < stop and len(hour) == 12, (symbol, t, "unexpected coverage"))
            traded = []
            for slot, row in enumerate(hour):
                check(len(row) == 12, (symbol, t, slot, "input width"))
                opening, closing = int(row[0]), int(row[6])
                # Infer the native units from the closed interval length.
                ticks, remainder = divmod(closing + 1 - opening, 300)
                check(remainder == 0 and ticks in (1000, 1000000)
                      and opening == (t + 300 * slot) * ticks, (symbol, t, slot, "time"))
                count, quote, buy = int(row[8]), Decimal(row[7]), Decimal(row[10])
                check(count >= 0 and 0 <= buy <= quote and (count == 0) == (quote == 0),
                      (symbol, t, slot, "volumes"))
                if count:
                    o, h, l, c = map(Decimal, row[1:5])
                    check(0 < l <= min(o, c) <= max(o, c) <= h, (symbol, t, slot, "OHLC"))
                    traded.append((o, h, l, c, quote, count, buy))
            if traded:
                # Compare one line for each expected hour and nothing for a dead hour.
                o, h, l, c, quote, count, buy = zip(*traded)
                expected = (t, o[0], max(h), min(l), c[-1], sum(quote), sum(count), sum(buy))
                line = actual.readline().rstrip("\r\n").split(",")
                check(len(line) == 8 and line[0].isdigit() and line[6].isdigit(),
                      (symbol, t, "missing or malformed output row"))
                observed = (int(line[0]), *map(Decimal, line[1:6]), int(line[6]), Decimal(line[7]))
                check(observed == expected, (symbol, t, "mismatch", observed, expected))
                included += 1
                partial += len(traded) < 12
                late_open += int(hour[0][8]) == 0
                early_close += int(hour[-1][8]) == 0
                stale_open_diff += Decimal(hour[0][1]) != o[0]
            else:
                empty += 1
            t += 3600
        check(t == stop, (symbol, t, "incomplete window"))
        check(actual.readline() == "", (symbol, "extra output row"))
    check(before == sha256(target), (symbol, "file changed during verification"))
    return {
        "sha256_gzip": before,
        "archives_verified": len(files),
        "source_5m_rows": (stop - start) // 300,
        "hourly_rows_matched": included,
        "zero_trade_hours_excluded": empty,
        "retained_hours_with_idle_slots": partial,
        "retained_hours_idle_first_slot": late_open,
        "retained_hours_idle_last_slot": early_close,
        "opens_different_from_first_source_slot": stale_open_diff,
    }


if __name__ == "__main__":
    results = {}
    for name in WINDOWS:
        results[name] = replay(name)
        print(name, results[name], flush=True)
    report = {"status": "passed", "symbols": results}
    (HERE / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii")
