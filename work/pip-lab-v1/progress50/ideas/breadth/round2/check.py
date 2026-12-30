"""Read two local public snapshots only. No strategy inputs or simulation."""
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


FIELD = Path(__file__).resolve().parents[4] / "field"
TICKERS = tuple(s + "USDT" for s in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"))
HOUR = 3_600_000
START = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp()) * 1000
END = START + 27 * 24 * HOUR
DECEMBER = set(range(START, END, HOUR))


def show(t):
    return datetime.fromtimestamp(t / 1000, UTC).strftime("%Y-%m-%d %HZ")


def unique_keys(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs)
    return result


def read(label, cutoff):
    design = (FIELD / "Design.json").read_bytes()
    terms = json.loads(design, object_pairs_hook=unique_keys)["terms"]
    data = json.loads((FIELD / f"{label}.json").read_bytes(), object_pairs_hook=unique_keys)
    assert data["plan"] == sha256(design).hexdigest()
    assert data["stage"] == label and data["halt"] is False
    assert data["asof"] * 1000 == cutoff
    assert {k for k in data["bars"] if k.endswith("USDT")} == set(TICKERS)
    assert len(terms["symbols"]) == len(data["attempts"])
    start = cutoff - 168 * HOUR
    result = {}
    for ticker in TICKERS:
        rows = data["bars"][ticker]
        attempt = data["attempts"][terms["symbols"].index(ticker)]
        assert attempt["method"] == "klines" and attempt["status"] == 200
        assert cutoff / 1000 <= attempt["at"] <= attempt["end"] <= data["done"]
        assert sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest() == attempt["digest"]
        assert len(rows) == 168
        for i, r in enumerate(rows):
            t = start + i * HOUR
            assert len(r) == 12 and type(r[0]) is int and type(r[6]) is int
            assert r[0] == t and r[6] == t + HOUR - 1 < cutoff
            o, h, l, c, v, q = (Decimal(r[k]) for k in (1, 2, 3, 4, 5, 7))
            assert all(x.is_finite() and x > 0 for x in (o, h, l, c, v, q))
            assert l <= min(o, c) <= max(o, c) <= h
            assert type(r[8]) is int and r[8] > 0
            result.setdefault(t, {})[ticker] = r
    assert len(result) == 168 and all(len(rows) == 7 for rows in result.values())
    print(label, show(start), "to", show(cutoff), "exclusive", len(DECEMBER & result.keys()), "in study")
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    a = read("a", END - 3 * HOUR)
    b = read("b", END + 3 * HOUR)
    overlap = a.keys() & b.keys()
    assert len(overlap) == 162 and all(a[t] == b[t] for t in overlap)
    union = a.keys() | b.keys()
    included = DECEMBER & union
    missing = DECEMBER - included
    assert len(union) == 174 and len(included) == 171
    assert missing == set(range(START, min(included), HOUR))
    reviews = range(START, END, 6 * HOUR)
    warmed = [d for d in reviews if set(range(d - 168 * HOUR, d, HOUR)) <= included]
    fits = [d for d in warmed if d + 25 * HOUR < END]
    earliest = min(d for d in range(START, END + HOUR, 6 * HOUR) if d >= min(included) + 168 * HOUR)
    latest = max(d for d in reviews if d + 25 * HOUR < END)
    assert earliest == END and not warmed and not fits
    print("rows", 7 * (len(a) + len(b)), "identical overlap", len(overlap) * 7)
    print("hours", len(union), "in study", len(included), "missing", len(missing), "out of study", len(union - DECEMBER))
    print("gap", show(min(missing)), "to", show(max(missing) + HOUR), "exclusive")
    print("first review after warmup", show(earliest), "last review allowing exit", show(latest))
    print("review times", len(reviews), "fully warmed", len(warmed), "eligible", len(fits))
