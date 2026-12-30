"""Independently rebuild the public request ledger and the seven ASCII CSV files."""
from __future__ import annotations

import json
import re
import runpy
from datetime import UTC
from decimal import Decimal
from email.utils import parsedate_to_datetime
from fractions import Fraction
from pathlib import Path


HERE = Path(__file__).resolve().parent
K = runpy.run_path(str(HERE / "kline.py"))
compare = runpy.run_path(str(HERE / "table.py"))["compare"]
require = K["require"]
identify = K["identify"]
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
HEADER = ("epoch", "open", "high", "low", "close", "volume", "turnover")
FIELDS = set("symbol page start stop path sent received date status bytes digest state error rows".split())
ALL_HOURS = {h for w in K["calendar"]() for h in w.ticks}


def file_bytes(path: Path) -> bytes:
    require(path.is_file() and not path.is_symlink(), "missing or redirected file " + path.name)
    return path.read_bytes()


def file_names(path: Path) -> set[str]:
    require(path.is_dir() and not path.is_symlink() and not path.is_junction(),
            "missing or redirected directory " + path.name)
    return {p.name for p in path.iterdir()}


def contract_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def sequence():
    for index, slot in enumerate(K["calendar"]()):
        for ticker in SYMBOLS:
            path = (f"/api/v1/market/candles?symbol={ticker}-USDT&type=1hour"
                    f"&startAt={slot.start}&endAt={slot.stop-1}")
            yield ticker, index, slot, path


def parse_record(payload: bytes, public_name, page, window, request_path, previous):
    r = K["decoded"](payload)
    require(isinstance(r, dict) and set(r) == FIELDS, "receipt schema")
    require(contract_bytes(r) == payload, "receipt formatting")
    for attr in ("sent", "received", "start", "stop", "page", "bytes", "rows"):
        require(type(r[attr]) is int, "non-integer " + attr)
    require((r["symbol"], r["page"], r["start"], r["stop"], r["path"]) ==
            (public_name, page, window.start, window.stop, request_path), "wrong request")
    require(r["sent"] >= int(K["END"].timestamp()) * 1000 and
            r["sent"] <= r["received"] < 10**13, "bad epoch milliseconds or order")
    if previous:
        require(r["sent"] - previous["sent"] >= 1250, "starts too close")
        require(r["sent"] >= previous["received"], "overlapping requests")
    require(r["date"] is None or type(r["date"]) is str, "bad Date type")
    require(r["status"] is None or
            (type(r["status"]) is int and 100 <= r["status"] <= 599), "bad HTTP status")
    require(r["state"] in ("ok", "stopped", "invalid"), "bad state")
    require(0 <= r["rows"] <= len(window.ticks), "invalid accepted count")
    require(r["bytes"] >= 0, "invalid byte count")
    if r["bytes"] == 0:
        require(r["digest"] is None, "digest recorded without bytes")
    else:
        require(type(r["digest"]) is str and re.fullmatch("[0-9a-f]{64}", r["digest"]),
                "invalid response digest")
    if r["state"] == "ok":
        require(r["error"] is None, "unexpected error")
    else:
        require(type(r["error"]) is str and r["error"].strip() and r["rows"] == 0,
                "missing error or admitted bad page")
    if r["state"] != "stopped":
        require(r["status"] == 200 and 0 < r["bytes"] <= 1_000_000, "unacceptable stored response")
    return r


def read_page(payload, receipt, slot):
    require(len(payload) == receipt["bytes"], "wrong response size")
    rows = K["envelope"](payload, receipt["digest"])
    try:
        data = K["strict_page"](rows, slot)
        for bar in data.values():
            require(Decimal(bar.quantity) > 0 and Decimal(bar.turnover) > 0,
                    "nonpositive base or quote volume")
        times = list(data)
        ascending = sorted(times)
        require(times == ascending or times[::-1] == ascending, "unordered response")
    except ValueError as failure:
        require(receipt["state"] == "invalid", "accepted invalid page: " + str(failure))
        return {}, len(rows), str(failure)
    require(receipt["state"] == "ok", "rejected admissible page")
    require(len(data) == receipt["rows"], "incorrect admitted count")
    direction = "short" if len(rows) < 2 else ("ascending" if times == ascending else "descending")
    return data, len(rows), direction


def delta_for_turnover(bar):
    """Return discrepancy relative to violated bound, or None for an in-range total."""
    q = Fraction(bar.quantity)
    lo = Fraction(bar.low) * q
    hi = Fraction(bar.high) * q
    amount = Fraction(bar.turnover)
    if lo <= amount <= hi:
        return None
    nearest = lo if amount < lo else hi
    diff = (amount - nearest) / nearest
    return {"epoch": bar.at, "bound": "low" if amount < lo else "high",
            "relative_difference": format(Decimal(diff.numerator) / Decimal(diff.denominator), ".14e"),
            "fraction": str(diff)}


def http_offset(record):
    if record["date"] is None:
        return None
    try:
        at = parsedate_to_datetime(record["date"])
        if at.tzinfo is None:
            return "invalid"
        return int(at.astimezone(UTC).timestamp()) * 1000 - record["received"]
    except (ValueError, TypeError, OverflowError, OSError):
        return "invalid"


def all_rows(data):
    for t in sorted(data):
        bar = data[t]
        yield (str(t), bar.opening, bar.high, bar.low, bar.closing, bar.quantity, bar.turnover)


def capture(root: Path, seal: str) -> tuple[dict, dict]:
    """Rebuild archive evidence and a separate equivalent of the operator manifest."""
    records = file_names(root / "records")
    bodies = file_names(root / "raw")
    require({p.name for p in root.glob("*.csv")} == {s + ".csv" for s in SYMBOLS},
            "extra or missing market output")
    admitted = {s: {} for s in SYMBOLS}
    receipts = {}
    reviewed = set()
    attempts = []
    stopped = False
    previous = None
    diagnostics = []
    for ticker, index, slot, path in sequence():
        label = f"{ticker}-{index}.json"
        entry = {"file": label, "page_hours": len(slot.ticks), "start": slot.start,
                 "stop_exclusive": slot.stop, "state": "unattempted",
                 "admitted": 0, "missing": len(slot.ticks)}
        attempts.append(entry)
        if stopped:
            continue
        require(label in records, "unexplained omitted attempt " + label)
        raw_record = file_bytes(root / "records" / label)
        try:
            record = parse_record(raw_record, ticker, index, slot, path, previous)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        receipts[label] = identify(raw_record)
        entry.update({"record_sha256": receipts[label], "state": record["state"],
                      "http": record["status"], "sent_ms": record["sent"],
                      "received_ms": record["received"], "date_offset_ms": http_offset(record),
                      "recorded_bytes": record["bytes"], "recorded_sha256": record["digest"]})
        previous = record
        if record["state"] == "stopped":
            stopped = True
            entry["raw_match"] = None
            continue
        require(label in bodies, "missing raw response " + label)
        raw = file_bytes(root / "raw" / label)
        try:
            data, offered, assessment = read_page(raw, record, slot)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        reviewed.add(label)
        entry.update({"raw_match": True, "raw_sha256": identify(raw), "response_rows": offered,
                      "assessment": assessment, "admitted": len(data),
                      "missing": len(slot.ticks) - len(data)})
        require(not admitted[ticker].keys() & data.keys(), "duplicate across time blocks")
        admitted[ticker].update(data)
        for bar in data.values():
            delta = delta_for_turnover(bar)
            if delta:
                diagnostics.append({"file": label, **delta})
    require(set(receipts) == records, "unexpected receipt after stop or extra receipt")
    require(reviewed == bodies, "unexpected raw body")
    require(len(attempts) == 63 and len(receipts) <= 63, "request count")
    summaries = {}
    files = {}
    counts = {}
    common = ALL_HOURS.copy()
    for ticker, data in admitted.items():
        filename = ticker + ".csv"
        try:
            stats = compare(file_bytes(root / filename), HEADER, all_rows(data), "\n")
        except ValueError as exc:
            raise ValueError(f"{filename}: {exc}") from exc
        absent = ALL_HOURS.difference(data)
        require(len(data) + len(absent) == 12504, "bad pair coverage")
        gap_spans = K["holes"](absent)
        require(sum(s[2] for s in gap_spans) == len(absent), "gap compression")
        files[filename] = stats["sha256"]
        counts[ticker] = len(absent)
        summaries[ticker] = {**stats, "missing": len(absent), "missing_spans": gap_spans}
        common.intersection_update(data)
    require(sum(row["missing"] for row in attempts) == sum(counts.values()), "gap accounting")
    require(sum(row["admitted"] for row in attempts) + sum(counts.values()) == 87528, "total rows")
    expected = dict(seal=seal, records=receipts, files=files, missing=counts, stopped=stopped,
                    calls=len(receipts))
    states = {state: sum(r["state"] == state for r in attempts)
              for state in ("ok", "invalid", "stopped", "unattempted")}
    report = dict(ledger=attempts, attempts=len(receipts), raw_matched=len(reviewed),
                  page_counts=states, markets=summaries, rows=87528 - sum(counts.values()),
                  missing=sum(counts.values()), shared_hours=len(common),
                  incomplete_utc_spans=K["holes"](ALL_HOURS - common),
                  turnover_exceptions=diagnostics)
    return expected, report
