"""Reconstruct the 24 synthetic pairs from the published experiment design."""

from fractions import Fraction


def _leg(units, shape):
    # Guarantee q-floor(74q/10000). Solve flat via the inverse inequality.
    if shape == "mark":
        quoted = units
    elif shape == "better":
        quoted = units * 41 // 40
    else:
        quoted = (units - 1) * 5000 // 4963 + 1
    minimum = quoted - 37 * quoted // 5000
    if shape == "flat" and minimum != units:
        raise AssertionError("unexpected flat outcome")
    return quoted, minimum


def _pair(p, shape):
    buy, lot = _leg(p, shape)
    sale, back = _leg(lot, shape)
    return dict(buy_out=buy, buy_min=lot, sell_in=lot, sell_out=sale, sell_min=back)


def _cost(p, depth, back, gas):
    # Convert the five-place slip percentage into a fraction only once.
    slip = Fraction(1, 10) + Fraction(100 * p, 500_000 * depth + p)
    rounded = Fraction(round(100_000 * slip), 10_000_000)
    factor = (1 - rounded) * Fraction(997, 1000)
    modeled = (p - gas) * factor**2 - gas
    return dict(gas=gas, risk=20 * (back - 2 * gas) >= 19 * p,
                estimate=19 * p <= 20 * modeled <= 20 * p)


def tests(rows) -> int:
    frames = {"eight": (400_000, 600_000, 800_000),
              "reference": (500_000, 750_000, 800_000)}
    pending = {}
    for frame, tiers in frames.items():
        for slot, depth in enumerate((30_000, 50_000, 100_000, 100_000)):
            for shape in ("mark", "flat", "better"):
                pending[frame, tiers[slot % 3], slot == 3, shape] = depth
    if type(rows) is not list or len(rows) != len(pending):
        raise ValueError("expected 24 synthetic rows")
    groups = {}
    for row in rows:
        if (type(row) is not dict or type(row.get("p")) is not int
                or type(row.get("bumped")) is not bool or type(row.get("shape")) is not str
                or type(row.get("frame")) is not str):
            raise ValueError("invalid grouping fields")
        key = row["frame"], row["p"], row["bumped"], row["shape"]
        depth = pending.pop(key, None)
        if depth is None:
            raise ValueError(("unexpected or duplicate row", key))
        _, p, bumped, shape = key
        expected = _pair(p, shape)
        raw = row.get("pair")
        if type(raw) is not dict or raw != expected or any(type(v) is not int for v in raw.values()):
            raise ValueError(("changed raw lot or price", key))
        groups.setdefault((p, shape), []).append(key)
        for label, gas in (("reference", 30_000 if bumped else 20_000), ("ceiling", 3_000)):
            observed = row.get(label)
            if type(observed) is not dict:
                raise ValueError(("cost fields missing", key, label))
            for field, value in _cost(p, depth, raw["sell_min"], gas).items():
                if type(observed.get(field)) is not type(value) or observed[field] != value:
                    raise ValueError(("cost attribution mismatch", key, label, field, value))
    if pending or len(groups) != 15 or sorted(map(len, groups.values())) != [1] * 6 + [2] * 9:
        raise ValueError("lost cross-frame or cross-condition pairings")
    return len(rows)
