"""Cross-check the two frozen hourly views of a single PIP-426 decision."""
import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas/round59"
PINS = {
    "Plan.md": "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
    "Sales.csv": "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
    "Freeze.json": "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
    "Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    "recovery/Hours.csv": "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    "critic/Hours.csv": "655acc0a573aa9814b18744f826cc1b268361eb7f1263b323d695debab304b08",
}
FEEDS = ("kucoin", "binance")
FIELDS = ["feed", "symbol", "hour", "open", "low", "close"]
DECISION = datetime(2025, 10, 8, 18, tzinfo=UTC)
HOURS = {h: (DECISION + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z")
         for h in range(-1, 74)}


def hours(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    assert next(rows) == FIELDS
    found = {feed: [] for feed in FEEDS}
    for row in rows:
        if row[1] != "ZEC" or not HOURS[-1] <= row[2] <= HOURS[73]:
            continue
        feed, _, stamp, opening, low, close = row
        prices = tuple(map(Decimal, (opening, low, close)))
        assert all(p.is_finite() and p > 0 for p in prices)
        assert prices[1] <= min(prices[0], prices[2])
        found[feed].append((stamp, prices))
    for feed, records in found.items():
        # Compare in original archive order before converting keys to a mapping.
        assert [stamp for stamp, _ in records] == list(HOURS.values()), feed
    return {feed: dict(records) for feed, records in found.items()}


def check():
    if not __debug__:
        raise RuntimeError("Enable assertions for this audit")
    raw = {name: (BASE / name).read_bytes() for name in PINS}
    for name, data in raw.items():
        assert hashlib.sha256(data).hexdigest() == PINS[name], name
    freeze, release = (json.loads(raw[name]) for name in ("Freeze.json", "Release.json"))
    assert freeze["study"] == release["study"] == "PIP-426"
    assert freeze["plan"] == PINS["Plan.md"] and release["freeze"] == PINS["Freeze.json"]
    assert freeze["extra_per_side"] == release["fees"] == [0, 200]
    assert freeze["normal_hold_hours"] == release["hold_hours"] == 72
    assert release["entry_delay_hours"] == 1
    for name in PINS.keys() - {"Release.json"}:
        assert release["files"][name] == PINS[name]
        if name.endswith("/Hours.csv"):
            assert freeze["local"][name] == PINS[name]

    sales = [r for r in csv.DictReader(io.StringIO(raw["Sales.csv"].decode("utf-8")))
             if r["decision"] == HOURS[0] and r["symbol"] == "ZEC"]
    assert len(sales) == 4 and {(r["window"], r["feed"], r["micro"]) for r in sales} == {
        ("full", f, m) for f in FEEDS for m in ("0", "200")}
    primary, critic = (hours(raw[name + "/Hours.csv"]) for name in ("recovery", "critic"))
    assert primary == critic
    coverage = {}
    for feed in FEEDS:
        marks = primary[feed]
        [exit_stamp] = {r["exit"] for r in sales if r["feed"] == feed}
        [end] = [h for h, stamp in HOURS.items() if stamp == exit_stamp]
        reason = "time" if end == 73 else "stop"
        assert 1 <= end <= 73
        assert all(r["entry"] == HOURS[1] and r["reason"] == reason
                   for r in sales if r["feed"] == feed)
        required = [-1, *range(1, end + 1)]
        assert all(marks[HOURS[i]] == critic[feed][HOURS[i]] for i in required)
        coverage[feed] = {
            "rows_each_archive": len(marks), "required_hours_including_gate": len(required),
            "stop_low_hours": min(end, 72), "stored_exit": exit_stamp, "reason": reason,
            "gate_close": str(marks[HOURS[-1]][2]), "entry_open": str(marks[HOURS[1]][0]),
            "decisive_open_low_close": list(map(str, marks[HOURS[51]])),
        }
    count = sum(map(len, primary.values()))
    return {
        "study": "PIP-426", "window": "full", "symbol": "ZEC", "decision": HOURS[0],
        "pinned_files": len(PINS), "sales": len(sales), "fields": FIELDS,
        "range_utc": [HOURS[-1], HOURS[73]], "decisive_hour": HOURS[51],
        "matching_feed_hours": count, "matching_decimal_prices": 3 * count,
        "required_distinct_hours": sum(v["required_hours_including_gate"] for v in coverage.values()),
        "feeds": coverage,
        "scope": "Archive comparison includes D and post-stop hours. Only D-1 and D+1 through each sale are required. Expiry uses the opening alone.",
        "limits": "Agreement confirms archived values only. No high, volume, intrahour timestamps, book depth, bid/ask quotes, order priority or fills are retained.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
