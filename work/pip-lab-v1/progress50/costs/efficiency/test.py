from itertools import product

from rule import choose


def history_for(first, second, prefix=200.0):
    prices = [100.0]
    for change in first + second:
        prices.append(prices[-1] + change)
    assert len(prices) == 25
    history = {name: (prefix,) * 168 for name in "BNB BTC ETH SOL TAO XRP ZEC".split()}
    history["ETH"] = (prefix,) * 143 + tuple(prices)
    return history


rise = (1,) * 12
flat = (0,) * 12
fall = (-1,) * 12
weak = (3, -2) * 6
boundary = (2, -1) * 6
above = (2, -1) * 5 + (3, -1)
cases = [
    ("missing original", rise, rise, None, None),
    ("flat", flat, flat, "ETH", None),
    ("rise", rise, rise, "ETH", "ETH"),
    ("fall", fall, fall, "ETH", None),
    ("weak first", weak, rise, "ETH", None),
    ("weak second", rise, weak, "ETH", None),
    ("equality first", boundary, rise, "ETH", None),
    ("equality second", rise, boundary, "ETH", None),
    ("above threshold", above, above, "ETH", "ETH"),
    ("flat first", flat, rise, "ETH", None),
    ("flat second", rise, flat, "ETH", None),
    ("cannot switch asset", rise, rise, "SOL", None),
    ("include earliest move", (-10,) + (1,) * 11, rise, "ETH", None),
    ("include latest move", rise, (1,) * 11 + (-10,), "ETH", None),
]
for label, first, second, original, expected in cases:
    observed = choose(history_for(first, second), original)
    assert observed == expected, (label, observed, expected)
print(f"{len(cases)} synthetic checks passed")


def enough_gain(block):
    gains = sum(x for x in block if x > 0)
    losses = sum(-x for x in block if x < 0)
    return gains > 2 * losses


blocks = [steps + (0,) * 9 for steps in product((-2, 0, 1, 3), repeat=3)]
accepted = 0
for first, second in product(blocks, repeat=2):
    expected = "ETH" if enough_gain(first) and enough_gain(second) else None
    observed = choose(history_for(first, second[::-1]), "ETH")
    assert observed == expected, (first, second, observed, expected)
    accepted += int(observed is not None)
print(f"{len(blocks) ** 2} gain-versus-loss checks passed, {accepted} accepted")
