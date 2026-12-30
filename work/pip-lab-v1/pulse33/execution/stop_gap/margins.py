"""Ex ante minimum bid and size. Only the pinned first book enters this calculation."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
import json

PIN = "bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb"
DEPTH = {"BTC-USD": 8, "ETH-USD": 6, "SOL-USD": 3}


def fixed(x, digits):
    units = x * 10 ** digits
    assert units == int(units)
    a, b = divmod(int(units), 10 ** digits)
    return f"{a}.{b:0{digits}d}"


def check():
    raw = (Path(__file__).resolve().parents[1] / "FirstBook.json").read_bytes()
    assert sha256(raw).hexdigest() == PIN
    first = json.loads(raw)
    assert first["status"] == "complete" and first["visit"] == "First"
    assert [b["market"] for b in first["books"]] == list(DEPTH)
    rows = []
    for book in first["books"]:
        p = book["point"]
        market = p["market"]
        rule = first["rules"][market]
        assert rule["matching"] == rule["trading"] == "Enabled" and rule["tick_size"] is None
        assert 0 <= book["receipt"]["seen_ns"] - book["source_us"] * 1000 <= 15_000_000_000
        minimum = F(rule["minimum_order_value"])
        assert minimum == 10
        precision, places = DEPTH[market], rule["counter_decimals"]
        assert precision == min(rule["base_decimals"], 3 if market == "SOL-USD" else 8)
        step, tick = F(1, 10**precision), F(1, 10**places)
        ask, size = F(p["ask"]), F(p["ask_size"])
        for capital in (8, 40000):
            cap = F((capital * 100) // 3, 100)
            for bps in (60, 120):
                f = F(bps, 10000)
                affordable = cap // (step * ask * (1 + f))
                visible = size // step
                q = min(affordable, visible) * step
                row = dict(market=market, capital=capital, fee_bps=bps, cap=fixed(cap, 2),
                           ask=p["ask"], ask_size=p["ask_size"], debit=None, minimum_bid=None,
                           depth_required=None, binding="ask_depth" if visible < affordable else "capital")
                rows.append(row)
                if q * ask < minimum:
                    row["binding"] = "minimum"
                    continue
                debit = F(ceil(100 * q * ask * (1 + f)), 100)
                threshold = max(minimum, debit / (1 - f)) / q
                bid = ceil(threshold / tick) * tick
                assert debit <= cap and q <= size
                assert floor(bid * q * (1 - f) * 100) >= debit * 100
                assert floor((bid - tick) * q * (1 - f) * 100) < debit * 100
                assert q * bid >= minimum
                row.update(debit=fixed(debit, 2), minimum_bid=fixed(bid, places),
                           depth_required=fixed(q, precision))
    assert sum(row["minimum_bid"] is not None for row in rows) == 6
    return dict(research_only=True, orders=0, first_sha256=PIN, observed_exits_used=0, thresholds=rows)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
