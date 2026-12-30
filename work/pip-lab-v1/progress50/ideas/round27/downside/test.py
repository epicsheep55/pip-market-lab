"""Timing counterexample, invented hourly offsets and cent prices. No real inputs."""

END = 36
CLOCK = tuple(range(0, END, 6))


def agree(left, right):
    for rows in (left, right):
        if tuple(t for t, _ in rows) != CLOCK:
            raise ValueError("Expected exactly one ordered row at each review")
        if any(type(t) is not int or s not in ("", "A", "B", "C") for t, s in rows):
            raise ValueError("Malformed timestamp or synthetic nomination")
    return [(t, a if a and a == b else "") for (t, a), (_, b) in zip(left, right)]


def purchased(rows, prices):
    # Only occupancy and lot counts matter. All entries fit and no stop is hit.
    busy = -1
    lots = []
    for d, name in rows:
        if not name or d <= busy or d + 25 >= END:
            continue
        buy, sell = (prices.get((h, name)) for h in (d + 1, d + 25))
        if not buy or not sell:
            raise ValueError("Required local price missing")
        units = 62 // buy
        assert 42 <= units * buy <= 62
        lots.append((d, name, units, buy, sell))
        busy = d + 25
    return lots


def must_block(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Incomplete comparison accepted")


left = list(zip(CLOCK, ("A", "B", "", "C", "", "")))
right = list(zip(CLOCK, ("C", "B", "A", "", "", "")))
x = {(1, "A"): 20, (25, "A"): 20, (7, "B"): 20, (31, "B"): 21}
y = {(1, "C"): 30, (25, "C"): 30, (7, "B"): 30, (31, "B"): 28}

old_x = purchased(left, x)
old_y = purchased(right, y)
assert [r[:2] for r in old_x] == [(0, "A")]
assert [r[:2] for r in old_y] == [(0, "C")]
assert not {r[:2] for r in old_x}.intersection(r[:2] for r in old_y)
shared = agree(left, right)
assert shared == [(0, ""), (6, "B"), (12, ""), (18, ""), (24, ""), (30, "")]
assert purchased(shared, x) == [(6, "B", 3, 20, 21)]
assert purchased(shared, y) == [(6, "B", 2, 30, 28)]

bad = [
    [(0, "C"), (7, "B"), *right[2:]],  # wrong timestamp
    [right[0], right[0], *right[2:]],   # duplicate hiding a missing row
    right[:-1],                         # missing blank
    right + [right[-1]],                # duplicate after the final row
    [*right[:1], (6, None), *right[2:]], # absent field cannot mean abstention
    [*right[:1], (6, " "), *right[2:]],  # malformed token
]
for rows in bad:
    must_block(agree, left, rows)
    must_block(agree, rows, right)
    must_block(agree, rows, rows)
for prices in (x, y):
    for hour in (7, 31):
        must_block(purchased, shared, {k: v for k, v in prices.items() if k[0] != hour})
print("6 timing, nomination and separate price assertions passed")
print(f"{3 * len(bad)} malformed schedule pairs and 4 missing price cases blocked")
