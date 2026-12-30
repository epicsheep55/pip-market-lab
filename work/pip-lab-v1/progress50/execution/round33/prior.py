"""Independent PIP-348 benchmark. Never request a quote or import the reader."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEPS = HERE.parents[1] / "steps"
PINS = {
    "market/Plan.md": "ba962a63f772e9b3efbdac7007db0f5169ccd224b8ff7d5b573cb32fae3fa9de",
    "size/Conditional.json": "65bd219328552fdcf74684fc7dbf9e5f3994576a5df34920ac2034443c0a8f91",
}
LOOKUP = {
    (500, 165): (400103, 386143, None),
    (500, 170): (400103, 386143, None),
    (750, 165): (600153, 576239, None),
    (750, 170): (600153, 576239, None),
    (1000, 165): (707311, 678065, 683148),
    (1000, 170): (706546, 677338, 683148),
}


def require(condition, context):
    if not condition:
        raise ValueError(context)


def _pairs(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate JSON key")
    return obj


def _reject(value):
    raise ValueError("nonfinite JSON number")


def read_json(content):
    return json.loads(content, object_pairs_hook=_pairs, parse_constant=_reject, parse_float=Decimal)


def uint(value, *, positive=False):
    return type(value) is int and int(positive) <= value < 2**64


def benchmark(rows):
    seen = set()
    for row in rows:
        require(uint(row["capital_cents"], positive=True), "capital")
        if row["capital_cents"] != 800:
            continue
        tier, size, bridge = (row[k] for k in ("tier_bps", "size", "bridge"))
        require(all(uint(n) for n in (tier, size, bridge)), "dimensions")
        key = (tier, size, bridge)
        require(key not in seen and (tier, size) in LOOKUP and bridge in (0, 1), "selection")
        seen.add(key)
        expected = LOOKUP[tier, size]
        require(uint(row["principal"], positive=True) and row["principal"] == expected[0], "principal")
        margin = Decimal(row["margin"])
        positive = expected[1 + bridge] is not None
        require(margin.is_finite() and (margin > 0) == positive and row["possible"] is positive,
                "opening room")
        require(row["required"] == expected[1 + bridge] and
                (not positive or uint(row["required"], positive=True)), "required")
    require(len(seen) == 12, "incomplete benchmark")


def load():
    for name, pin in PINS.items():
        content = (STEPS / name).read_bytes()
        require(sha256(content).hexdigest() == pin, "frozen source changed")
        if name.endswith(".json"):
            table = read_json(content)
    require(table["actual_fees"] is False and table["live_authority"] is False and
            table["fresh_price_pairs"] == table["verified_trades"] == 0, "benchmark scope")
    benchmark(table["rows"])
    return [row for row in table["rows"] if row["capital_cents"] == 800]


def compare(tier, size, back):
    require(uint(tier) and uint(size) and (tier, size) in LOOKUP, "lookup")
    require(back is None or uint(back, positive=True), "sale minimum")
    return tuple("blocked" if n is None else "missing" if back is None else
                 "at_or_above" if back >= n else "below" for n in LOOKUP[tier, size][1:])


def selftest():
    rows = load()
    bad = [rows[:-1], rows + rows[:1]]
    for key, value in (("principal", 400104), ("capital_cents", 828), ("size", 166),
                       ("bridge", True), ("tier_bps", 1000), ("possible", False),
                       ("required", 386142), ("margin", "0")):
        bad.append([{**rows[0], key: value}] + rows[1:])
    for invalid in bad:
        try:
            benchmark(invalid)
        except ValueError:
            continue
        raise ValueError("invalid lookup accepted")
    for key, (_, low, high) in LOOKUP.items():
        require(compare(*key, None)[0] == "missing", "missing minimum")
        for pos, barrier in enumerate((low, high)):
            if barrier is None:
                require(compare(*key, 2**64 - 1)[pos] == "blocked", "blocked setup")
            else:
                require(compare(*key, barrier - 1)[pos] == "below" and
                        compare(*key, barrier)[pos] == "at_or_above", "threshold")
    print("12 frozen rows, 10 rejected mutations, 8 threshold edges and 4 blocked setups checked")


if __name__ == "__main__":
    selftest()
