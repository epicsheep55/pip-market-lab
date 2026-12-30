from rule import choose


TICKERS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FLAT = (100.0,) * 168


def pattern(early=108.0, quiet=102.0, start=100.0, end=106.0):
    # Shared endpoints separate three groups of six hourly changes.
    return FLAT[:149] + (
        100.0, 104.0 if early >= 104.0 else 100.0, early, 100.0, 100.0, 100.0, 100.0,
        100.0, 100.0, quiet, 100.0, 100.0, start,
        start, start, start, start, start, end,
    )


def check(label, expected, original=None, **values):
    history = {name: values.get(name, FLAT) for name in TICKERS}
    assert all(len(series) == 168 and min(series) > 0 for series in history.values())
    actual = choose(history, original)
    assert actual == expected, (label, expected, actual)
    print("PASS", label)


if __name__ == "__main__":
    rise = tuple(float(i) for i in range(1, 169))
    signal = pattern()
    check("flat", None, "ETH")
    check("steady rise", None, BTC=rise)
    check("steady fall", None, SOL=rise[::-1])
    check("upward expansion", "ETH", ETH=signal)
    check("different original", "ETH", "BTC", ETH=signal)
    check("downward expansion", None, SOL=pattern(end=94.0))
    check("widening instead of compression", None, BNB=pattern(early=101.0))
    check("equal ranges", None, BNB=pattern(early=102.0))
    check("flat middle interval", None, BNB=pattern(quiet=100.0))
    check("gain equals middle range", None, ZEC=pattern(end=102.0))
    check("above high but gain too small", None, ZEC=pattern(start=102.0, end=103.0))
    check("just above threshold", "TAO", TAO=pattern(end=102.0001))
    check("strongest proportional breakout", "XRP", BNB=pattern(quiet=105.0, end=108.0), XRP=signal)
    check("ineligible larger jump", "BTC", BTC=signal, ZEC=pattern(early=101.0, end=130.0))
    check("alphabetical tie across scales", "BTC", ETH=signal, BTC=tuple(p * 2 for p in signal))
    check("prior prefix irrelevant", "SOL", SOL=(200.0,) * 149 + signal[-19:])
