"""Read only the first frozen book. Exact displayed capacities and midpoint spreads."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
FIRST = "bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb"


def _finite(value):
    """Print an exact decimal for a finite, positive rational without float rounding."""
    whole, rest = divmod(value.numerator, value.denominator)
    tail = ""
    while rest:
        digit, rest = divmod(10 * rest, value.denominator)
        tail += str(digit)
        assert len(tail) < 100
    return str(whole) + ("." + tail if tail else "")


def _spread(ask, bid):
    scaled = 20_000 * (ask - bid) * 1_000_000 / (ask + bid)
    units, rem = divmod(scaled.numerator, scaled.denominator)
    units += int(2 * rem >= scaled.denominator)
    whole, sub = divmod(units, 1_000_000)
    return f"{whole}.{sub:06d}"


def _book(path, pin, visit):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == pin
    data = json.loads(raw)
    assert data["visit"] == visit and data["status"] == "complete"
    out = {}
    for book in data["books"]:
        p = book["point"]
        market = p["market"]
        assert market == book["market"] and market not in out
        assert data["rules"][market]["counter_currency"] == "USD"
        assert 0 <= book["receipt"]["seen_ns"] - 1000 * book["source_us"] == book["age_ns"] <= 15_000_000_000
        ask, bid, qa, qb = (Fraction(p[k]) for k in ("ask", "bid", "ask_size", "bid_size"))
        assert ask > bid > 0 and min(qa, qb) > 0
        out[market] = dict(spread_bps=_spread(ask, bid),
                           ask_capacity_usd=_finite(ask * qa), bid_capacity_usd=_finite(bid * qb))
    assert set(out) == {"BTC-USD", "ETH-USD", "SOL-USD"}
    return out


def check():
    return _book(ROOT / "FirstBook.json", FIRST, "First")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
