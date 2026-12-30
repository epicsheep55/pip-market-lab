"""PIP-403. Read-only, independent PIP-388 nomination and horizon audit."""
from collections import Counter, deque
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import file_digest, sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
BASE = "progress50/ideas/round47/"
PINS = {
    "progress50/ideas/round51/Plan.md": "15f38d96dee957f4b878a78446c3dcf5bd43df5e9002d84743064dbda9299060",
    BASE+"Plan.md": "96b04c5aa701d49e2534c591100390782e3db430aee382ff8420d8225d362f32",
    BASE+"Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    BASE+"breadth/Freeze.json": "fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf",
    BASE+"breadth/Receipt.json": "5d30995629899edda5d763b1c67a8b73bf2a8b54fb1b6f1a4d7393d311dff68e",
}
SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FEEDS = ("kucoin", "binance")
START, RESET, END = [int(datetime(year, month, 1, tzinfo=UTC).timestamp()) // 3600
                     for year, month in ((2025, 8), (2026, 8), (2026, 12))]
DATES = range(START, END, 6)
LABELS = range((START-168)*3600, DATES[-1]*3600, 3600)


def stamp(hour):
    return datetime.fromtimestamp(hour*3600, UTC).strftime("%Y-%m-%dT%H:%MZ")


def checked(name, expected):
    path = LAB / name
    assert path.resolve() == path and path.is_relative_to(LAB)
    with path.open("rb") as fp:
        assert file_digest(fp, "sha256").hexdigest() == expected, name
    return path


def inputs():
    paths = {name: checked(name, digest) for name, digest in PINS.items()}
    # Verify the prior release by content hash only. No account results are parsed.
    seal = json.loads(paths[BASE+"breadth/Freeze.json"].read_bytes())
    evidence = json.loads(paths[BASE+"breadth/Receipt.json"].read_bytes())
    assert evidence["freeze"] == PINS[BASE+"breadth/Freeze.json"]
    assert seal["plan"] == PINS[BASE+"Plan.md"]
    assert not evidence["missing"] and not evidence["duplicates"]
    record = {f: checked(BASE+"breadth/"+f, evidence["files"][f]) for f in ("Ranks.csv", "Choices.csv")}
    readers = {}
    for name, digest in (("progress50/ideas/round41/breadth/prepare.py", seal["reader"]),
                         *((n, p) for n, p in seal["helpers"].items() if not n.endswith("round37/breadth/prepare.py"))):
        readers[name] = runpy.run_path(str(checked(name, digest)))
    return record, evidence, readers


def closes(feed, readers):
    # Only the archive decoders are borrowed. Construct the clock and ranks here.
    if feed == "kucoin":
        decoder = readers["progress50/ideas/round35/breadth/extract.py"]
        bars = decoder["kucoin"]({s: LABELS for s in SYMS})
    else:
        decoder = readers["progress50/ideas/round41/breadth/prepare.py"]
        bars = decoder["binance"](SYMS, LABELS, readers["progress50/transfer/history.py"]["PIN"])
    book = []
    for expected in SYMS:
        values = []
        for hour in LABELS:
            sym, t, row = next(bars)
            assert (sym, t) == (expected, hour)
            close = row[3]
            assert isinstance(close, Decimal) and close.is_finite() and close > 0
            values.append(close)
        book.append(values)
    assert next(bars, None) is None
    return book


def signature(block):
    # The independent implementation works on a time-major sliding window.
    assert len(block) == 168
    day = list(block)[143:]
    growth = sum(last > first for first, last in zip(day[0], day[-1], strict=True))
    points = Counter()
    weak = 0
    for prev, current in zip(day[:-1], day[1:], strict=True):
        signs = [(b > a) - (b < a) for a, b in zip(prev, current, strict=True)]
        if signs.count(-1) > 3:
            weak += 1
            points.update(j for j, x in enumerate(signs) if x == 1)
    vector = [points[i] for i in range(7)]
    ordered = sorted(vector, reverse=True)
    maximum = ordered[0]
    chosen = SYMS[vector.index(maximum)] if growth > 3 and maximum > ordered[1] else ""
    return (growth, weak, *vector, maximum, vector.count(maximum), chosen)


def match(fp, digest, fields):
    line = (",".join(map(str, fields)) + "\n").encode("ascii")
    assert fp.readline() == line, ("record mismatch", fields[:2])
    digest.update(line)


def totals(schedule, start):
    clock = [d for d in schedule if d >= start]
    named = {d for d in clock if schedule[d]}
    old = {d for d in clock if d + 25 < END}
    new = {d for d in clock if d + 26 < END}
    assert old == new and max(old) == END - 30
    return dict(dates=len(clock), blank=len(clock)-len(named), nonblank=len(named),
                prior_eligible=len(named & old), delayed_eligible=len(named & new),
                late_nonblank=len(named-new), late_blank=len(set(clock)-new-named),
                eligible_hours_changed=len(old ^ new), eligible_names_changed=len((old ^ new) & named),
                moved_entry_and_exit=len(new & named))


def main():
    paths, previous, readers = inputs()
    assert len(DATES) == 1948 and DATES[-488] == RESET
    assert len(LABELS) == previous["hours_per_symbol"] == 11850
    ranks, choices = sha256(), sha256()
    schedule, counts = {}, {}
    with paths["Ranks.csv"].open("rb") as fp:
        match(fp, ranks, ("feed","decision","rising","down_hours",*SYMS,"maximum","ties","winner"))
        for feed in FEEDS:
            book = closes(feed, readers)
            block = deque(maxlen=168)
            saved = {}
            for t, row in zip(LABELS, zip(*book, strict=True), strict=True):
                block.append(row)
                d = t // 3600 + 1
                if d in DATES:
                    result = signature(block)
                    match(fp, ranks, (feed, stamp(d), *result))
                    saved[d] = result[-1]
            del book, block
            assert list(saved) == list(DATES)
            schedule[feed] = saved
            for label, start in (("full", START), ("restart", RESET)):
                key = feed + "|" + label
                counts[key] = totals(saved, start)
                assert counts[key]["nonblank"] == previous["counts"][key]["reasons"]["chosen"]
        assert not fp.read(1)
    with paths["Choices.csv"].open("rb") as fp:
        match(fp, choices, ("decision","kucoin","binance"))
        for d in DATES:
            match(fp, choices, (stamp(d), *(schedule[f][d] for f in FEEDS)))
        assert not fp.read(1)
    regenerated = {"Ranks.csv": ranks.hexdigest(), "Choices.csv": choices.hexdigest()}
    assert regenerated == previous["files"]
    assert len({d for d in DATES if d+25>=END}) == 4
    return dict(inputs=PINS, program=sha256(Path(__file__).read_bytes()).hexdigest(),
                recomputed_equal_to_original=regenerated, rank_rows=len(DATES)*2, choice_rows=len(DATES),
                hours_per_symbol=len(LABELS), feed_symbol_hours=2*7*len(LABELS),
                counts=counts, last_eligible_review=stamp(END-30),
                first_ineligible_review=stamp(END-24), exclusive_end=stamp(END),
                missing=0, duplicates=0, ranking_disagreements=0)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(main(), indent=2, sort_keys=True))
