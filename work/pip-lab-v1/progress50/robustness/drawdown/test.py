from rule import choose


tickers = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
flat = (100.0,) * 168
rise = tuple(100.0 + i for i in range(168))
fall = tuple(reversed(rise))
peak = (80.0,) + (100.0,) * 166
cases = [
    ("no nomination", None, rise, None),
    ("flat", "ETH", flat, None),
    ("rise", "BTC", rise, "BTC"),
    ("fall", "SOL", fall, None),
    ("small loss", "XRP", flat[:-1] + (99.99,), None),
    ("small gain", "ZEC", flat[:-1] + (100.01,), "ZEC"),
    ("exactly 15 percent", "ETH", peak + (85.0,), None),
    ("below 15 percent", "ETH", peak + (85.01,), "ETH"),
    ("above 15 percent", "ETH", peak + (84.99,), None),
    ("recovered trough", "TAO", (100.0, 84.0) + (120.0,) * 166, None),
    ("cumulative drop", "BNB", peak[:-2] + (95.0, 90.0, 85.0), None),
    ("trough before peak", "SOL", (100.0, 90.0) + (150.0,) * 166, "SOL"),
    ("recovered exact boundary", "BTC", (100.0, 200.0, 170.0) + (210.0,) * 165, None),
]

for label, original, closes, expected in cases:
    history = dict.fromkeys(tickers, rise)
    if original is not None:
        history[original] = closes
    assert len(closes) == 168, label
    actual = choose(history, original)
    assert actual == expected, (label, actual, expected)
print(f"{len(cases)} synthetic cases passed")
