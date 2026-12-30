from rule import choose


symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
flat = (100.0,) * 168
rise = tuple(float(i) for i in range(1, 169))
fall = rise[::-1]


def path(end=106.0, first=100.0, middle=102.0):
    # The 98 and 110 balance each other around 104 in the third block.
    return ((first,) * 66 + (middle,) * 48 + (98.0,) + (104.0,) * 46
            + (110.0, 109.0, 108.0, 107.0, 107.0, 106.0, end))


def check(name, expected, original=None, reverse=False, **overrides):
    history = {s: overrides.get(s, flat) for s in (symbols[::-1] if reverse else symbols)}
    assert all(len(v) == 168 and min(v) > 0 for v in history.values())
    before = history.copy()
    actual = choose(history, original)
    assert actual == expected, (name, actual, expected)
    assert history == before, name
    passed.append(name)


passed = []
check("flat", None, original="ETH")
check("rise without dip", None, BTC=rise)
check("fall", None, SOL=fall)
check("qualifying dip", "BTC", BTC=path())
check("original differs", "BTC", original="SOL", BTC=path(), SOL=rise)
check("flat six hours", None, BTC=path(110.0))
check("at third mean", None, BTC=path(104.0))
check("below third mean", None, BTC=path(103.0))
check("equal first two means", None, BTC=path(first=102.0))
check("equal last two means", None, BTC=path(middle=104.0))
check("falling first pair", None, BTC=path(first=103.0))
check("largest proportional dip", "SOL", BTC=tuple(10 * p for p in path()), SOL=path(105.0))
check("alphabetical tie", "ETH", reverse=True, ETH=path(), XRP=path())
check("last six excluded from means", "BTC", BTC=path()[:-6] + (500.0,) * 5 + (106.0,))
check("oldest 18 excluded", "BTC", BTC=(500.0,) * 18 + path()[18:])
print(f"{len(passed)} synthetic scenarios passed")
