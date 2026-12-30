"""Strict offline reading, time qualification and integrity checks. No network operations."""
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from study import ASSETS, SLOTS, D, check, levels, public_rules

ROOT = Path(__file__).resolve().parent
CAPTURES = ROOT / "captures"
SOURCE = ROOT.parent / "spot_fit_213"
SOURCE_HASHES = {
    "kucoin_rules.json": "b7d1db0e2c2223ead33e1974795735df76aae3440b33b98928e2dbf50732e74d",
    "kucoin_quotes.json": "7c70eb33bd7408f43a697cba945949b2c564abc43c9004054e6962d2f3e2ae76",
}
HOST = "api.kucoin.com"
PATH = "/api/v1/market/orderbook/level2_20?symbol="
CLOCKS = {slot: datetime(2026, 12, 29, int(slot[:2]), 30, tzinfo=UTC) for slot in SLOTS}
WINDOW = timedelta(minutes=5)
FIRST = CLOCKS[SLOTS[0]]
LAST_CLOSE = CLOCKS[SLOTS[-1]] + WINDOW
MARGIN = timedelta(seconds=15)
GAP = timedelta(seconds=1.5)
LIMIT = 16_384
NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,18})?\Z", re.ASCII)
REQUIRED = {"Plan.md", "study.py", "records.py", "collect.py", "report.py",
            "check_local.py", "Synthetic.json", "review/check.py"}
STOP_NAMES = {"http_status", "http_headers", "quota", "challenge", "redirect", "media",
              "body_length", "invalid_payload", "transport", "tls", "deadline", "interrupted",
              "clock_order", "unexpected_error", "access", "payment", "authentication"}


def runtime():
    check(sys.version_info[:2] == (3, 12) and sys.flags.isolated == 1 and sys.flags.no_site == 1
          and sys.dont_write_bytecode and not sys.flags.optimize, "use Python 3.12 -B -I -S")


def now():
    return datetime.now(UTC)


def instant(value):
    dt = datetime.fromisoformat(value)
    check(dt.tzinfo == UTC and value.endswith("+00:00"), "UTC required")
    return dt


def sha(content):
    return hashlib.sha256(content).hexdigest()


def digest(path):
    return sha(path.read_bytes())


def encode(obj):
    return (json.dumps(obj, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
            + "\n").encode("ascii")


def save(path, obj):
    """Exclusive creation even for partial writes. A partial file is never silently replaced."""
    raw = encode(obj)
    with path.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return sha(raw)


def strict_pairs(pairs):
    result = dict(pairs)
    check(len(pairs) == len(result), "duplicate field")
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=strict_pairs,
                      parse_constant=lambda s: check(False, "nonfinite number"))


def load(path):
    return parse(path.read_text(encoding="utf-8"))


def rules():
    for name, expected in SOURCE_HASHES.items():
        check(digest(SOURCE / name) == expected, "prior input changed")
    return public_rules(load(SOURCE / "kucoin_rules.json"), load(SOURCE / "kucoin_quotes.json"))


def verify_freeze():
    runtime()
    path = ROOT / "Freeze.json"
    receipt = load(path)
    check(receipt["study"] == "PIP-219" and instant(receipt["utc"]) < FIRST
          and receipt["inputs"] == SOURCE_HASHES, "invalid freeze metadata")
    check(REQUIRED <= set(receipt["files"]), "incomplete freeze")
    for file, expected in receipt["files"].items():
        local = (ROOT / file).resolve()
        check(local.is_relative_to(ROOT) and digest(local) == expected, "frozen study changed")
    return digest(path), rules()


def request_path(asset):
    check(asset in ASSETS, "outside roster")
    return PATH + asset + "-USDT"


def data_from(raw):
    """Endpoint contract admits only order-book numbers and fixed field names."""
    check(0 < len(raw) <= LIMIT, "unexpected length")
    doc = parse(raw.decode("ascii"))
    check(type(doc) is dict and set(doc) == {"code", "data"} and doc["code"] == "200000",
          "invalid envelope")
    data = doc["data"]
    check(type(data) is dict and set(data) == {"asks", "bids", "sequence", "time"},
          "invalid book")
    check(type(data["time"]) is int and 10**12 <= data["time"] < 10**13, "invalid time")
    check(type(data["sequence"]) is str and re.fullmatch("[0-9]{1,24}", data["sequence"]),
          "invalid sequence")
    for side in ("bids", "asks"):
        check(type(data[side]) is list and len(data[side]) <= 20, "invalid side")
        for pair in data[side]:
            check(type(pair) is list and len(pair) == 2 and
                  all(type(v) is str and NUMBER.fullmatch(v) for v in pair), "invalid level")
    return data


def exclusion(record, rule):
    slot = record["slot"]
    book = record["data"]
    start = instant(record["start"])
    end = instant(record["end"])
    server = instant(record["http_date"])
    stamp = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=book["time"])
    if not CLOCKS[slot] <= start <= end < CLOCKS[slot] + WINDOW:
        return "request_outside_window"
    if not CLOCKS[slot] <= stamp < CLOCKS[slot] + WINDOW:
        return "exchange_outside_window"
    age = record["age"]
    if age is not None and (type(age) is not int or not 0 <= age <= 15):
        return "cache_age"
    for stamp, reason in ((server, "http_time"), (stamp, "exchange_time")):
        if not start - MARGIN <= stamp <= end + timedelta(seconds=2):
            return reason
    for side, direction in (("bids", -1), ("asks", 1)):
        pairs = levels(book, side)
        if not pairs:
            return "empty_side"
        last = None
        for price, size in pairs:
            if min(price, size) <= 0:
                return "nonpositive"
            if price % rule["priceIncrement"] or size % rule["baseIncrement"]:
                return "increment"
            if last is not None and direction * (price - last) <= 0:
                return "price_order"
            last = price
    if D(book["asks"][0][0]) <= D(book["bids"][0][0]):
        return "crossed_or_locked"
    return None


def check_record(r, slot, asset, rule, previous_end):
    check((r["slot"], r["asset"], r["path"], r["method"], r["host"]) ==
          (slot, asset, request_path(asset), "GET", HOST), "record identity")
    start, end = instant(r["start"]), instant(r["end"])
    check(CLOCKS[slot] <= start <= CLOCKS[slot] + WINDOW - MARGIN, "late start")
    check(start <= end, "time moved backwards")
    if previous_end is not None:
        check(start >= previous_end + GAP and r["gap_ns"] >= 1_500_000_000, "insufficient spacing")
    else:
        check(r["gap_ns"] is None, "first observation gap")
    if r["sent"] is not None:
        check(start <= instant(r["sent"]) < CLOCKS[slot] + WINDOW
              and instant(r["sent"]) <= end, "send time")
    if r["state"] == "stopped":
        check(r["reason"] in STOP_NAMES and "raw" not in r and "data" not in r, "stop record")
        return end
    check(r["sent"] and r["status"] == 200, "unconfirmed read")
    raw = r["raw"].encode("ascii")
    check(r["sha256"] == sha(raw) and r["bytes"] == len(raw)
          and r["data"] == data_from(raw), "payload integrity")
    reason = exclusion(r, rule)
    check(r["reason"] == reason and r["state"] == ("excluded" if reason else "valid"),
          "observation qualification")
    return end


def inspect(ruleset, freeze_hash, clock_time, folder=CAPTURES):
    """Reconstruct a 42-row inventory from sealed captures. Never recover a partial clock."""
    books, grid, clocks = {}, [], {}
    prior = None
    halted = None
    prior_clock = None
    if folder.exists():
        check(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(),
              "capture path")
        check({p.name for p in folder.iterdir()} <= set(SLOTS) | {"VenueBlocked.json"},
              "unexpected capture files")
    for slot in SLOTS:
        directory = folder / slot
        until = CLOCKS[slot] + WINDOW
        status = ("after_stop" if halted else "missed" if clock_time >= until else
                  "pending" if clock_time < CLOCKS[slot] else "open")
        records = {}
        if directory.exists():
            check(directory.is_dir() and not directory.is_symlink() and not directory.is_junction(),
                  "capture directory")
            check(halted is None, "record after stop")
            if not (directory / "End.json").is_file():
                halted = status = "interrupted"
            else:
                begin = load(directory / "Begin.json")
                end = load(directory / "End.json")
                check(begin["slot"] == end["slot"] == slot and begin["public_clear"] is True
                      and begin["freeze"] == freeze_hash and begin["previous"] == prior
                      and end["begin"] == digest(directory / "Begin.json"), "clock chain")
                started_at, ended_at = instant(begin["utc"]), instant(end["utc"])
                check(CLOCKS[slot] <= started_at < until and started_at <= ended_at <= clock_time,
                      "clock timing")
                hashes = end["files"]
                expected = ASSETS[:len(hashes)]
                check(set(hashes) == set(expected), "capture order")
                names = {a + ".json" for a in expected} | {"Begin.json", "End.json"}
                check({p.name for p in directory.iterdir()} == names, "clock files")
                previous = None
                for asset in expected:
                    name = directory / (asset + ".json")
                    check(digest(name) == hashes[asset], "capture changed")
                    r = load(name)
                    check(instant(r["start"]) >= started_at, "preclaim observation")
                    previous = check_record(r, slot, asset, ruleset[asset], previous)
                    check(previous <= ended_at, "postseal observation")
                    records[asset] = r
                    if r["state"] == "valid":
                        books[slot, asset] = r["data"]
                    if r["state"] == "stopped":
                        check(asset == expected[-1], "observation after stop")
                        halted = r["reason"]
                status = end["status"]
                check(status in {"stopped", "complete", "window_closed"}, "unknown seal status")
                check((status == "stopped") == bool(halted), "stop mismatch")
                if not halted:
                    check((status == "complete") == (len(hashes) == len(ASSETS)), "missing record")
                    if status == "window_closed":
                        check(ended_at > until - MARGIN, "early window close")
                prior = digest(directory / "End.json")
                prior_clock = ended_at
        clocks[slot] = status
        for asset in ASSETS:
            row = {"slot": slot, "asset": asset, "state": status, "request_attempt": None}
            if asset in records:
                r = records[asset]
                row.update(state=r["state"], reason=r["reason"], start=r["start"], end=r["end"],
                           request_attempt=r["sent"] is not None, http_status=r["status"],
                           record_sha256=hashes[asset])
                if r["state"] != "stopped":
                    row.update(exchange_ms=r["data"]["time"], sequence=r["data"]["sequence"],
                               http_date=r["http_date"], age=r["age"], ask_levels=len(r["data"]["asks"]),
                               bid_levels=len(r["data"]["bids"]), body_sha256=r["sha256"])
            elif status == "stopped":
                row["state"] = "after_stop"
            grid.append(row)
    blocked = folder / "VenueBlocked.json"
    if blocked.exists():
        receipt = load(blocked)
        when = instant(receipt["utc"])
        check(receipt["freeze"] == freeze_hash and receipt["previous"] == prior
              and when <= clock_time and (prior_clock is None or prior_clock <= when),
              "blocked receipt order")
        halted = "venue_blocked"
        for slot in SLOTS:
            if clocks[slot] in ("open", "pending", "missed") and CLOCKS[slot] + WINDOW > when:
                clocks[slot] = "venue_blocked"
        for row in grid:
            if clocks[row["slot"]] == "venue_blocked":
                row["state"] = "venue_blocked"
    check(len(grid) == 42, "inventory size")
    inventory = dict(clocks=clocks, halt=halted, head=prior, grid=grid, valid=len(books),
                     request_attempts=sum(r["request_attempt"] is True for r in grid),
                     unknown_attempts=any(s == "interrupted" for s in clocks.values()))
    return inventory, books
