from rule import choose


cases = (
    ("no nomination", None, (1, 2, 3, 4), None),
    ("flat", "BTC", (100, 100, 100, 100), None),
    ("rise", "TAO", (100, 101, 102, 103), "TAO"),
    ("fall within limit", "XRP", (10000, 9999, 9998, 9997), None),
    ("unchanged last hour", "ETH", (100, 101, 102, 102), None),
    ("49 bp below peak", "SOL", (10000, 9900, 9940, 9951), "SOL"),
    ("exactly 50 bp", "SOL", (10000, 9900, 9940, 9950), None),
    ("51 bp below peak", "SOL", (10000, 9900, 9940, 9949), None),
    ("peak inside window", "ZEC", (9800, 10000, 9900, 9950), None),
    ("partial bounce", "BNB", (10000, 9900, 8500, 9700), None),
    ("recovered after sharp dip", "BNB", (10000, 9900, 8500, 9990), "BNB"),
    ("ignore fifth last close", "ETH", (20000, 10000, 9900, 9940, 9951), "ETH"),
)

for name, original, tail, expected in cases:
    history = {ticker: tuple(map(float, range(1, 169)))
               for ticker in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")}
    if original is not None:
        history[original] = (float(tail[0]),) * (168 - len(tail)) + tuple(map(float, tail))
    actual = choose(history, original)
    assert actual == expected, (name, actual, expected)

print(f"{len(cases)}/{len(cases)} synthetic reversal checks passed")
