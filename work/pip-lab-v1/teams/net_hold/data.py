"""Read only the local, previously checked broad USDT hourly series."""
from __future__ import annotations

import calendar
import csv
import io
import math
import re
import struct
import sys
import zipfile
from datetime import UTC, datetime
from decimal import Decimal as Dec
from typing import NamedTuple

from record import LAB, LATE, SYMS, digest, raw, read, require

H = 3600
BASE = 1719792000 // H
WINDOWS = {
    "explore": ("2024-08", "2025-08"),
    "validation": ("2025-08", "2026-02"),
    "later": ("2026-02", "2026-08"),
    "extension": ("2026-08", "2026-12"),
    "continuous": ("2025-08", "2026-12"),
}


def hour(ym):
    return int(datetime.fromisoformat(ym + "-01").replace(tzinfo=UTC).timestamp()) // H


def month(h):
    return datetime.fromtimestamp(h * H, UTC).strftime("%Y-%m")


def bounds(window):
    return tuple(map(hour, WINDOWS[window]))


class Signal(NamedTuple):
    winner: str | None
    regime: int
    eligible: int
    rising: int


class Prices:
    def __init__(self, bars, zero):
        self.bars = bars
        self.zero = zero
        self.end = zero + len(next(iter(bars.values())))
        require(all(len(x) == self.end - zero for x in bars.values()), "jagged tape")

    def bar(self, s, h):
        require(self.zero <= h < self.end, "price beyond source")
        return self.bars[s][h - self.zero]

    def signal(self, d, syms, rules):
        i = d - self.zero
        require(168 <= i and d <= self.end and list(syms) == sorted(syms), "signal scope")
        inputs = []
        for s in syms:
            history = self.bars[s][i - 168:i]
            inputs.append(rules.row(history) if all(history) else None)
        n = sum(v is not None for v in inputs)
        up = sum(v is not None and v[2] > 0 for v in inputs)
        regime = 0
        if n >= 4:
            regime = 1 if up / n >= .6 else -1 if up / n <= .4 else 0
        winner = rules.pick(11, inputs, syms, None)
        require(winner is None or regime in (1, -1), "neutral candidate")
        return Signal(None if winner is None else syms[winner], regime, n, up)

    def series(self, first, last, syms):
        sys.path.insert(0, str(LAB / "engine"))
        try:
            import rules
        finally:
            sys.path.pop(0)
        require(tuple(sorted(syms)) == syms and 6 <= len(syms) <= 7, "universe")
        out = {d: self.signal(d, syms, rules) for d in range(first, last, 6)}
        require(all(v.eligible == len(syms) for v in out.values()), "incomplete ranking")
        return out


def old_records():
    meta = read(LAB / "inputs/majors.json")
    buf = raw(LAB / "inputs/majors.bin")
    layout = struct.Struct("<7d")
    count = hour("2026-08") - BASE
    require(tuple(meta["symbols"]) == SYMS and meta["hours"] == count
            and meta["start"] == BASE * H and meta["end"] == hour("2026-08") * H
            and meta["group"] == "majors" and meta["sha"] == digest(buf)
            and meta["bar"] == "open high low close quote count takerQuote"
            and meta["source"] == "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078"
            and len(buf) == count * 7 * layout.size, "Round 1 record")
    records = {}
    for j, s in enumerate(SYMS):
        series = list(layout.iter_unpack(buf[j * count * layout.size:(j + 1) * count * layout.size]))
        for op, hi, lo, close, q, trades, buy in series:
            require(all(map(math.isfinite, (op, hi, lo, close, q, trades, buy)))
                    and 0 < lo <= min(op, close) <= max(op, close) <= hi
                    and q > 0 and trades > 0 and trades.is_integer() and 0 <= buy <= q,
                    "invalid original bar")
        require(len(series) == count, "incomplete original")
        records[s] = series
    return records


NUMBER = re.compile(r"[0-9]{1,25}(?:\.[0-9]{1,14})?")
EPS = Dec("0.00000001")


def late_hour(r, t):
    require(len(r) == 12 and all(NUMBER.fullmatch(v) for v in r), "column format")
    require(int(r[0]) == t * 1_000_000 and int(r[6]) == (t + H) * 1_000_000 - 1,
            "missing or misordered hour")
    op, hi, lo, close, base, quote, bought, buyer_quote = (Dec(r[i]) for i in (1, 2, 3, 4, 5, 7, 9, 10))
    trades = int(r[8])
    require(0 < lo <= min(op, close) <= max(op, close) <= hi and 0 <= bought <= base
            and 0 <= buyer_quote <= quote and min(trades, base, quote) > 0, "inactive or inverted")
    require(Dec("0.999") * lo * base <= quote <= Dec("1.001") * hi * base, "total volume")
    for volume, value in ((bought, buyer_quote), (base - bought, quote - buyer_quote)):
        require(Dec("0.999") * lo * max(0, volume - EPS) <= value + EPS
                and max(0, value - EPS) <= Dec("1.001") * hi * (volume + EPS), "split volume")
    return tuple(map(float, (op, hi, lo, close, quote, trades, buyer_quote)))


def late_rows(blob, side, s, ym):
    name = f"{s}-1h-{ym}.zip"
    require(s in SYMS and ym in LATE and 0 < len(blob) <= 250_000 and 0 < len(side) <= 256
            and side.decode("ascii").split() == [digest(blob), name], "bad archive pair")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        require(z.namelist() == [name[:-4] + ".csv"], "unexpected member")
        member = z.infolist()[0]
        require(0 < member.file_size <= 350_000 and not member.flag_bits & 1
                and member.compress_type in (0, 8), "invalid CSV")
        body = z.read(member).decode("ascii")
    first = hour(ym)
    series = [late_hour(row, (first + i) * H)
              for i, row in enumerate(csv.reader(io.StringIO(body), strict=True))]
    y, m = map(int, ym.split("-"))
    require(len(series) == calendar.monthrange(y, m)[1] * 24, "incomplete month")
    return series


def load():
    all_rows = old_records()
    prior = sum(map(len, all_rows.values()))
    for s in SYMS:
        for ym in LATE:
            require(BASE + len(all_rows[s]) == hour(ym), "calendar gap")
            p = LAB / "later_archive" / f"{s}-1h-{ym}.zip"
            all_rows[s].extend(late_rows(raw(p, 250_000), raw(p.with_suffix(".zip.CHECKSUM"), 256),
                                         s, ym))
    tape = Prices(all_rows, BASE)
    count = sum(map(len, all_rows.values()))
    require(tape.end == hour("2026-12") and count - prior == 20_496, "combined coverage")
    return tape, dict(original_bars=prior, later_bars=count - prior, symbols=SYMS,
                      total_bars=count, first=BASE * H, end_exclusive=tape.end * H,
                      missing_bars=0, checked_later_pairs=28)
