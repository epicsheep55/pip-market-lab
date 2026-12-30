"""PIP-365 clock only. Review occupancy is evidence, never an exclusion."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "source"
PINS = {
    "Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
}
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FIRST, RESET, END = (datetime(y, m, 1, tzinfo=UTC) for y, m in ((2025, 8), (2026, 8), (2026, 12)))
H = timedelta(hours=1)
HEADER = ("feed", "decision", "symbol", "restart")


def fits(d):
    return d + 25 * H < END


def raw(name):
    path = SOURCE / name
    assert path == path.resolve()
    buf = path.read_bytes()
    assert sha256(buf).hexdigest() == PINS[name], name
    return buf


def rows(name, columns):
    table = csv.DictReader(StringIO(raw(name).decode("ascii")), strict=True)
    assert table.fieldnames == columns.split()
    for row in table:
        assert None not in row and None not in row.values()
        yield row


def encode(items):
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(items)
    return stream.getvalue().encode("ascii")


def build():
    assert (fits(END - 26 * H), fits(END - 25 * H), fits(END - 24 * H)) == (True, False, False)
    assert fits(END - 30 * H) and not fits(END - 24 * H)
    metadata = json.loads(raw("Choices.json"))
    assert metadata["files"]["Picks.csv"] == PINS["Picks.csv"]
    assert json.loads(raw("Agreement.json"))["primary"] == PINS["Receipt.json"]
    assert json.loads(raw("Receipt.json"))["files"]["Reviews.csv"] == PINS["Reviews.csv"]
    slots = [FIRST + i * 6 * H for i in range((END - FIRST) // (6 * H))]
    dates = {d.strftime("%Y-%m-%dT%H:%MZ"): d for d in slots}
    assert len(dates) == 1948 and slots[-488] == RESET
    picks = {}
    for stamp, row in zip(dates, rows("Picks.csv", "decision kucoin binance"), strict=True):
        assert row["decision"] == stamp
        for feed in FEEDS:
            assert row[feed] in ("", *SYMS)
            picks[feed, stamp] = row[feed]
    # Build before reading any occupancy flags. No old status enters the clock.
    schedule, late = [], []
    for feed in FEEDS:
        for stamp, d in dates.items():
            name = picks[feed, stamp]
            if name:
                item = (feed, stamp, name, int(d >= RESET))
                (schedule if fits(d) else late).append(item)
    kept = {(f, t) for f, t, _, _ in schedule}
    excluded = {(f, t) for f, t, _, _ in late}
    assert len(kept) == len(schedule) and len(excluded) == len(late)
    assert kept.isdisjoint(excluded)
    assert kept | excluded == {key for key, name in picks.items() if name}
    expected = {(w, f, m, stamp) for w, first in (("full", FIRST), ("restart", RESET))
                for f in FEEDS for m in FEES for stamp, d in dates.items() if d >= first}
    assert len(expected) == 9744
    checks = {}
    busy = {f: set() for f in FEEDS}
    for row in rows("Reviews.csv", "window signal execution mode micro decision symbol status used"):
        if row["mode"] != "daily" or row["signal"] != row["execution"]:
            continue
        window, feed, fee, stamp = (row[k] for k in ("window", "signal", "micro", "decision"))
        key = window, feed, fee, stamp
        assert key in expected, ("Unexpected or duplicate review", key)
        expected.remove(key)
        counts = checks.setdefault("|".join(key[:3]), Counter())
        counts["reviews"] += 1
        assert row["symbol"] == picks[feed, stamp]
        occupied = row["status"] == "busy"
        assert (row["status"] == "blank") == (not row["symbol"])
        if not row["symbol"]:
            counts["blank"] += 1
        elif (feed, stamp) in kept:
            counts["eligible"] += 1
            assert row["status"] != "late"
            if occupied:
                counts["formerly_busy_eligible"] += 1
                busy[feed].add(stamp)
        else:
            assert (feed, stamp) in excluded and (occupied or row["status"] == "late")
            counts["late"] += 1
    assert not expected, "Missing review"
    summary = {}
    for window, start in (("full", FIRST), ("restart", RESET)):
        for feed in FEEDS:
            valid = {t for f, t in kept if f == feed and dates[t] >= start}
            omitted = {t for f, t in excluded if f == feed and dates[t] >= start}
            assert len(valid) + len(omitted) == metadata["overlap"][window][feed]
            key = window + "|" + feed
            summary[key] = dict(eligible=len(valid), late=len(omitted), original=len(valid) + len(omitted))
            for fee in FEES:
                stats = checks[key + "|" + fee]
                assert stats["reviews"] == metadata["overlap"][window]["dates"]
                assert stats["eligible"] == len(valid) and stats["late"] == len(omitted)
                assert stats["reviews"] == stats["blank"] + len(valid) + len(omitted)
    blobs = {"Schedule.csv": encode(schedule), "Late.csv": encode(late)}
    receipt = dict(inputs=PINS, program=sha256(Path(__file__).read_bytes()).hexdigest(),
                   reviews=sum(c["reviews"] for c in checks.values()), gaps=0, duplicates=0,
                   previously_busy_in_any_matched_daily_review={f: len(busy[f]) for f in FEEDS},
                   checked=checks, summary=summary, eligible=len(schedule), late=len(late),
                   files={f: sha256(blob).hexdigest() for f, blob in blobs.items()})
    blobs["Receipt.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("ascii")
    return blobs, receipt


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.argv[1:] in (["save"], ["verify"])
    outputs, evidence = build()
    for name, data in outputs.items():
        path = HERE / name
        if sys.argv[1] == "save":
            with path.open("xb") as f:
                f.write(data)
        assert path.read_bytes() == data
        print(name, sha256(data).hexdigest())
    print(evidence["summary"], evidence["previously_busy_in_any_matched_daily_review"])
