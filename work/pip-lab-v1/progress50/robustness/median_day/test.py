from rule import choose


def endpoints(*prices):
    assert len(prices) == 7
    hourly = [500.0] * 168
    hourly[23::24] = map(float, prices)
    return tuple(hourly)


rise = tuple(float(i) for i in range(1, 169))
fall = rise[::-1]
boundary = (4096, 3072, 2304, 1728, 2592, 3888)
cases = [
    ("no nomination", rise, None, None),
    ("flat", (100.0,) * 168, "BTC", None),
    ("rise", rise, "BTC", "BTC"),
    ("fall despite rising alternatives", fall, "BTC", None),
    ("one jump", (100.0,) * 72 + (400.0,) * 96, "BTC", None),
    ("exact zero median", endpoints(*boundary, 4860), "BTC", None),
    ("below zero median", endpoints(*boundary, 4859), "BTC", None),
    ("above zero median", endpoints(*boundary, 4861), "BTC", "BTC"),
    ("oldest endpoint matters", endpoints(4095, *boundary[1:], 4860), "BTC", "BTC"),
    ("net decline but positive median", endpoints(16, 20, 25, 30, 36, 9, 3), "BTC", "BTC"),
]

for label, series, original, expected in cases:
    history = dict.fromkeys("BNB BTC ETH SOL TAO XRP ZEC".split(), rise)
    history["BTC"] = series
    actual = choose(history, original)
    assert actual == expected, (label, actual, expected)

print(f"{len(cases)} synthetic cases passed")
