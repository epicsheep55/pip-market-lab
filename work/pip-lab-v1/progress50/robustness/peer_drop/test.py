from itertools import product

from rule import choose


names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def history_for(own, peers, nominee="SOL", trap=False):
    moves = iter(peers)
    history = {}
    for i, name in enumerate(names):
        move = own if name == nominee else next(moves)
        scale = 2.0 ** i
        base = 128.0 * scale
        around = 2 * base if trap else base
        history[name] = (around,) * 143 + (base,) + (around,) * 23 + (base + scale * move,)
    return history


cases = [
    ("absent", None, 1, [1] * 6, None),
    ("flat", "SOL", 0, [0] * 6, None),
    ("rise", "SOL", 1, [1] * 6, "SOL"),
    ("fall", "SOL", -1, [-1] * 6, None),
    ("flat nominee", "BTC", 0, [1] * 6, None),
    ("falling nominee", "XRP", -1, [1] * 6, None),
    ("isolated nominee", "BNB", 100, [0] * 6, None),
    ("isolated peer", "ZEC", 1, [100, -1, -1, -1, -1, -1], None),
    ("zero remaining mean", "ETH", 1, [9, 4, -1, -1, -1, -1], None),
    ("positive remaining mean", "TAO", 1, [9, 5, -1, -1, -1, -1], "TAO"),
    ("tied leaders", "SOL", 1, [9, 9, -2, -2, -2, -2], "SOL"),
    ("24 intervals", "SOL", 1, [1] * 6, "SOL"),
]
for label, original, own, peers, expected in cases:
    h = history_for(own, peers, original or "SOL", label == "24 intervals")
    assert all(len(closes) == 168 for closes in h.values())
    assert choose(h, original) == expected, label

# Each move is measured in units of 1/128. Check each omission separately.
checked = 0
for peers in product((-1, 0, 1), repeat=6):
    passes = all(sum(peers[:i] + peers[i + 1:]) > 0 for i in range(6))
    expected = "SOL" if passes else None
    assert choose(history_for(1, peers), "SOL") == expected, peers
    checked += 1
print(f"Passed {len(cases)} named cases and {checked} explicit omission comparisons")
