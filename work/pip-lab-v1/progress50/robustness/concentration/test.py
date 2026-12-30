from rule import choose


def closes(changes, prior):
    assert len(changes) <= 48
    values = [prior] * 119 + [100.0]
    for change in changes + [0] * (48 - len(changes)):
        values.append(values[-1] + change)
    assert len(values) == 168 and min(values) > 0
    return tuple(values)


cases = [
    ("no nomination", None, [1] * 48, 100.0, None),
    ("flat", "SOL", [], 100.0, None),
    ("steady rise", "BTC", [1] * 48, 100.0, "BTC"),
    ("steady fall", "ETH", [-1] * 48, 100.0, None),
    ("one gain", "TAO", [2], 100.0, None),
    ("three jumps", "BNB", [8, 0, 7, 0, 9], 100.0, None),
    ("fewer than six gains", "XRP", [1] * 5, 100.0, None),
    ("half including first hour", "SOL", [1] * 6, 100.0, "SOL"),
    ("half including last hour", "ZEC", [0] * 42 + [1] * 6, 100.0, "ZEC"),
    ("unequal gains at half", "SOL", [4, 3, 4, 3, 4, 3, 3], 100.0, "SOL"),
    ("above half", "SOL", [4, 3, 4, 3, 4, 3, 2], 100.0, None),
    ("below half", "SOL", [4, 3, 4, 3, 4, 3, 3, 1], 100.0, "SOL"),
    ("last jump dominates", "BTC", [1] * 47 + [50], 100.0, None),
    ("positive despite loss", "ETH", [1] * 6 + [-5], 100.0, "ETH"),
    ("net zero", "ETH", [1] * 6 + [-6], 100.0, None),
    ("net negative", "ETH", [1] * 6 + [-7], 100.0, None),
    ("older jump ignored", "XRP", [1] * 6, 1.0, "XRP"),
]

other = closes([2] * 48, 100.0)
for name, original, changes, prior, expected in cases:
    history = dict.fromkeys(("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), other)
    if original is not None:
        history[original] = closes(changes, prior)
    actual = choose(history, original)
    assert actual == expected, (name, actual, expected)
print(f"{len(cases)} synthetic cases passed")
