"""Verify static KuCoin evidence and calendar eligibility only. No strategy selection."""
from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ARCHIVE = LAB / "venue_public"
PAIR = ("SOL", "BTC")
LEFT = datetime(2025, 8, 1, tzinfo=UTC)
RIGHT = datetime(2026, 12, 1, tzinfo=UTC)
ARCHIVE_LEFT = datetime(2025, 7, 25, tzinfo=UTC)
ARCHIVE_RIGHT = datetime(2026, 12, 28, tzinfo=UTC)
HOUR = timedelta(hours=1)
PIN = {
    "venue_public/Manifest.json": "da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e",
    "teams/spot_fit_213/kucoin_quotes.json": "7c70eb33bd7408f43a697cba945949b2c564abc43c9004054e6962d2f3e2ae76",
    "teams/spot_fit_213/kucoin_rules.json": "b7d1db0e2c2223ead33e1974795735df76aae3440b33b98928e2dbf50732e74d",
    "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
}


def checked(path, digest):
    assert path.resolve() == path
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path
    return raw


def source(symbol, manifest):
    records = {}
    received = []
    for page in range(9):
        name = f"{symbol}-{page}.json"
        rec = json.loads(checked(ARCHIVE / "records" / name, manifest["records"][name]))
        left = int((ARCHIVE_LEFT + timedelta(days=60 * page)).timestamp())
        right = min(left + 1440 * 3600, int(ARCHIVE_RIGHT.timestamp()))
        assert (rec["symbol"], rec["page"], rec["start"], rec["stop"]) == (symbol, page, left, right)
        assert rec["path"] == (f"/api/v1/market/candles?symbol={symbol}-USDT&type=1hour"
                                f"&startAt={left}&endAt={right - 1}")
        assert (rec["state"], rec["status"], rec["error"]) == ("ok", 200, None)
        assert int(ARCHIVE_RIGHT.timestamp()) * 1000 <= rec["sent"] <= rec["received"]
        received.append(datetime.fromtimestamp(rec["received"] / 1000, UTC).isoformat())
        raw = checked(ARCHIVE / "raw" / name, rec["digest"])
        assert len(raw) == rec["bytes"]
        reply = json.loads(raw)
        assert reply["code"] == "200000"
        rows = reply["data"]
        expected = list(range(left, right, 3600))
        assert len(rows) == rec["rows"] == len(expected)
        assert [int(r[0]) for r in rows] in (expected, expected[::-1])
        for row in rows:
            assert len(row) == 7 and all(type(v) is str for v in row)
            t, op, cl, hi, lo, vol, amount = row
            o, c, h, l, v, a = map(D, row[1:])
            assert all(x.is_finite() and x > 0 for x in (o, c, h, l, v, a))
            assert l <= min(o, c) <= max(o, c) <= h and l * v <= a <= h * v
            when = datetime.fromtimestamp(int(t), UTC)
            assert when not in records
            records[when] = [t, op, hi, lo, cl, vol, amount]
    digest = manifest["files"][symbol + ".csv"]
    rows = csv.reader(io.StringIO(checked(ARCHIVE / (symbol + ".csv"), digest).decode("ascii")))
    assert next(rows) == ["epoch", "open", "high", "low", "close", "volume", "turnover"]
    assert list(rows) == [records[k] for k in sorted(records)]
    assert len(records) == 12504 and manifest["missing"][symbol] == 0
    trimmed = {k: r for k, r in records.items() if LEFT <= k < RIGHT}
    assert len(trimmed) == (RIGHT - LEFT) // HOUR
    return trimmed, dict(csv_sha256=digest, pages=len(received), receipt_range_utc=[min(received), max(received)],
                         source_rows=len(records), study_hours=len(trimmed),
                         prior_hours=(LEFT - ARCHIVE_LEFT) // HOUR, later_hours=(ARCHIVE_RIGHT - RIGHT) // HOUR,
                         missing_hours=0, repeated_hours=0, inconsistent_ohlcv=0)


def terms(docs):
    rules = docs["teams/spot_fit_213/kucoin_rules.json"]
    quotes = docs["teams/spot_fit_213/kucoin_quotes.json"]
    for doc in (rules, quotes):
        assert doc["status"] == 200 and doc["method"] == "GET"
        assert RIGHT < datetime.fromisoformat(doc["start"]) <= datetime.fromisoformat(doc["end"])
    fields = dict(step="baseIncrement", minimum="baseMinSize", maximum="baseMaxSize",
                  quote_step="quoteIncrement", quote_min="quoteMinSize", quote_max="quoteMaxSize",
                  tick="priceIncrement", min_funds="minFunds")
    result = dict(rules_received_utc=rules["end"], fee_received_utc=quotes["end"])
    for sym in PAIR:
        rule, = [q for q in rules["items"] if q["symbol"] == sym + "-USDT"]
        quote, = [q for q in quotes["items"] if q["symbol"] == sym + "-USDT"]
        assert rule["baseCurrency"] == sym and rule["quoteCurrency"] == rule["feeCurrency"] == "USDT"
        assert (rule["enableTrading"], rule["callauctionIsEnabled"]) == (True, False)
        assert D(rule["takerFeeCoefficient"]) == D(quote["takerCoefficient"]) == 1
        assert D(quote["takerFeeRate"]) == D("0.001")
        got = {k: rule[v] for k, v in fields.items()}
        assert got == docs["teams/quantity_hold/Rules.json"][sym]
        result[sym] = dict(**got, fee_rate=quote["takerFeeRate"], fee_currency=rule["feeCurrency"])
    return result


def calendar(times):
    dates = [LEFT + timedelta(days=i) for i in range((RIGHT - LEFT).days)]
    mondays = [d for d in dates if d.weekday() == 0]
    early, late, full = [], [], []
    for d in mondays:
        start, last, entry, sale = d - 169 * HOUR, d - HOUR, d + HOUR, d + 73 * HOUR
        if start < LEFT:
            early.append(d.date().isoformat())
        elif sale >= RIGHT:
            late.append(d.date().isoformat())
        else:
            assert all(start + i * HOUR in times for i in range(169))
            assert last - start == timedelta(days=7) and last + HOUR == d
            assert all(entry + i * HOUR in times for i in range(73))
            full.append(d)
    return dict(total_mondays=len(mondays), excluded_history=early, excluded_exit=late,
                calendar_eligible=len(full), first_decision=full[0].isoformat(), last_decision=full[-1].isoformat(),
                last_scheduled_exit=(full[-1] + 73 * HOUR).isoformat(),
                passive_liquidation=(RIGHT - HOUR).isoformat())


def audit():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    docs = {n: json.loads(checked(LAB / n, digest)) for n, digest in PIN.items()}
    result = dict(inputs=PIN, metadata=terms(docs), markets={})
    tables = {}
    for sym in PAIR:
        tables[sym], result["markets"][sym] = source(sym, docs["venue_public/Manifest.json"])
    assert tables["SOL"].keys() == tables["BTC"].keys()
    result["calendar"] = calendar(tables["SOL"].keys())
    result["freeze_sha256"] = sha256((HERE.parent / "freeze/Freeze.md").read_bytes()).hexdigest()
    result["source_check_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    return tables, result


if __name__ == "__main__":
    _, summary = audit()
    receipt = HERE / "Source.json"
    report = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["--save"]:
        with receipt.open("xb") as f:
            f.write(report)
    else:
        assert sys.argv[1:] == []
    assert receipt.read_bytes() == report
    print(report.decode("ascii"))
