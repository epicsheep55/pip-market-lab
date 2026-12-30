"""Synthetic E+24 opening reference only. No price retrieval or settlement."""
from decimal import Decimal

DUE = 24 * 3600  # synthetic seconds after entry, no earlier stop
EXPECTED = ("AA-USDT", "sell", 62, "open")  # quantity in base increments


def reference(q):
    if not isinstance(q, dict):
        return None
    if any(type(q.get(k)) is not int for k in ("stamp", "received", "units")):
        return None
    if q["stamp"] != DUE or not q["stamp"] <= q["received"] <= DUE:
        return None
    if tuple(q.get(k) for k in ("pair", "side", "units", "field")) != EXPECTED:
        return None
    p = q.get("price")
    return p if isinstance(p, Decimal) and p.is_finite() and p > 0 else None


if __name__ == "__main__":
    valid = dict(pair="AA-USDT", side="sell", units=62, field="open",
                 stamp=86400, received=86400, price=Decimal("1.25"))
    bad = {
        "stale": valid | dict(stamp=86399),
        "future": valid | dict(stamp=86401, received=86401),
        "late": valid | dict(received=86401),
        "impossible receipt": valid | dict(received=86399),
        "missing quote": None,
        "missing price": {k: v for k, v in valid.items() if k != "price"},
        "missing stamp": {k: v for k, v in valid.items() if k != "stamp"},
        "wrong asset": valid | dict(pair="BB-USDT"),
        "wrong currency": valid | dict(pair="AA-USD"),
        "wrong side": valid | dict(side="buy"),
        "wrong size": valid | dict(units=61),
        "close mark": valid | dict(field="close"),
        "zero": valid | dict(price=Decimal(0)),
        "nonfinite": valid | dict(price=Decimal("NaN")),
    }
    assert reference(valid) == Decimal("1.25")
    for case, row in bad.items():
        assert reference(row) is None, case
    print(f"{1 + len(bad)} checks passed: 1 reference, {len(bad)} unresolved")
