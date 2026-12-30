from rule import choose


def series(points):
    # The 168 prior hours put the newest six daily endpoints at 47 to 167.
    assert len(points) == 6
    prices = [float(points[0])] * 168
    for hour, value in zip((47, 71, 95, 119, 143, 167), points):
        prices[hour:] = [float(value)] * (168 - hour)
    return tuple(prices)


def run():
    rise = series((100, 103, 106, 109, 112, 115))
    flat = series((100,) * 6)
    stale = (50.0,) * 47 + series((100, 110, 100, 100, 100, 100))[47:]
    cases = (
        ("no nomination", None, rise, None),
        ("flat among large peers", "BTC", flat, None),
        ("rising", "BTC", rise, "BTC"),
        ("falling", "ETH", series((100, 97, 94, 91, 88, 85)), "ETH"),
        ("one jump", "BTC", series((100, 100, 500, 500, 500, 500)), None),
        ("two jumps", "BTC", series((100, 100, 500, 500, 100, 100)), None),
        ("up exactly 1%", "BTC", series((100, 110, 100, 100, 100, 101)), None),
        ("down exactly 1%", "BTC", series((100, 110, 100, 100, 100, 99)), None),
        ("just over up", "BTC", series((100, 110, 100, 100, 100, 101.001)), "BTC"),
        ("just over down", "BTC", series((100, 110, 100, 100, 100, 98.999)), "BTC"),
        ("prior denominator", "BTC", series((100, 110, 100, 100, 100, 99.005)), None),
        ("only first three large", "BTC", series((100, 103, 97, 100, 100, 100)), "BTC"),
        ("older move excluded", "BTC", stale, None),
    )
    for label, original, closes, expected in cases:
        history = dict.fromkeys(("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), rise)
        if original is not None:
            history[original] = closes
        assert choose(history, original) == expected, label
    # All five-day patterns of flat days and moves between 100 and 110.
    for mask in range(32):
        points = [100]
        for bit in range(5):
            points.append(210 - points[-1] if mask & (1 << bit) else points[-1])
        history["SOL"] = series(points)
        expected = "SOL" if mask.bit_count() >= 3 else None
        assert choose(history, "SOL") == expected, mask
    print(f"{len(cases)} named cases and 32 daily patterns passed")


if __name__ == "__main__":
    run()
