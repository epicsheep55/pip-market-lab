"""Validate the frozen appointment grid, independently of execution prices."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas"
PIN = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
COINS = {"", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def _read(name, pin):
    raw = (BASE / name).read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"changed archive {name}")
    return raw


def _grid(choices, start, end):
    grid = []
    t = start
    for r in choices:
        if (r["decision"] != t.strftime("%Y-%m-%dT%H:00Z") or t >= end
                or any(r[f] not in COINS for f in FEEDS)):
            raise ValueError("invalid appointment or missing grid row")
        grid.append((r["decision"], r["kucoin"], r["binance"], t + timedelta(hours=73) >= end))
        t += timedelta(hours=6)
    if t != end:
        raise ValueError("incomplete calendar")
    return grid


def _source():
    agreement = json.loads(_read("round59/Agreement.json", PIN))
    if (agreement["study"] != "PIP-426" or not agreement["original_choices"]
            or (agreement["entry_delay_hours"], agreement["hold_hours"]) != (1, 72)):
        raise ValueError("changed delay or nominations")
    prior = json.loads(_read("round47/Release.json", agreement["prior"]))
    if prior["files"]["breadth/Choices.csv"] != agreement["schedule"]:
        raise ValueError("prior release and nomination source disagree")
    choices = _read("round47/breadth/Choices.csv", agreement["schedule"])
    full = _grid(csv.DictReader(StringIO(choices.decode("ascii"))), START["full"], END)
    grid = dict(full=full, restart=full[(START["restart"] - START["full"]).days * 4:])
    archived = defaultdict(list)
    reviews = _read("round59/Reviews.csv", agreement["files"]["Reviews.csv"])
    for r in csv.DictReader(StringIO(reviews.decode("ascii"))):
        archived[r["window"], r["feed"], r["micro"]].append(r)
    if archived.keys() != set(product(START, FEEDS, FEES)):
        raise ValueError("wrong source coverage")
    return grid, archived


def _check(grid, signal, rows, reference=None):
    if len(rows) != len(grid) or (reference is not None and len(reference) != len(grid)):
        raise ValueError("missing or extra reviews")
    counts = dict(reviews=len(grid), nominations=0, blank=0, too_late=0, truncated=0,
                  late_slots=0, busy_late=0, common=0, conflicting=0, signal_only=0)
    appointments = set()
    for i, ((stamp, k, b, late), r) in enumerate(zip(grid, rows, strict=True)):
        symbol, other = (k, b) if signal == "kucoin" else (b, k)
        status = r["status"]
        if (r["decision"], r["symbol"]) != (stamp, symbol):
            raise ValueError("calendar or nomination changed")
        if reference is not None and any(r[f] != reference[i][f] for f in ("decision", "symbol", "status")):
            raise ValueError("archived diagonal status mismatch")
        if ((not symbol) != (status == "blank")
                or status not in ("blank", "busy", "close", "open", "bought", "late")
                or (status == "late") != (bool(symbol) and late and status != "busy")):
            raise ValueError("invalid blank, occupancy or expiry priority")
        counts["late_slots"] += late
        counts["blank"] += not symbol
        if symbol:
            appointments.add((stamp, symbol))
            counts["nominations"] += 1
            counts["too_late"] += late
            counts["truncated"] += status == "late"
            counts["busy_late"] += late and status == "busy"
            counts["common"] += symbol == other
            counts["conflicting"] += bool(other) and symbol != other
            counts["signal_only"] += not other
    if (len(appointments) != counts["nominations"]
            or counts["too_late"] != counts["truncated"] + counts["busy_late"]):
        raise ValueError("duplicated appointment or unexplained truncation")
    return counts


def analyze(cases):
    if cases.keys() != set(product(START, FEEDS, FEEDS, FEES)):
        raise ValueError("expected all sixteen paths")
    grids, archived = _source()
    result = {}
    for key in sorted(cases):
        window, signal, execution, micro = key
        control = archived[window, signal, micro] if signal == execution else None
        result["|".join(key)] = _check(grids[window], signal, cases[key]["reviews"], control)
    return result
