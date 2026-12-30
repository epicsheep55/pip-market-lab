from rule import choose


def check():
    flat = (400.0,) * 25
    narrow = tuple(398.5 + i / 16 for i in range(25))
    wide = tuple(376.0 + i for i in range(25))
    falling = tuple(424.0 - i for i in range(25))
    # Eleven zero changes, one unit change, twelve two-unit changes.
    boundary = (393.0, 392.0) + (394.0, 392.0) * 4 + (394.0, 396.0, 398.0) + (400.0,) * 12
    above = boundary[:2] + (400.125,) + boundary[3:]
    cases = (
        ("abstention", wide, None, None),
        ("flat", flat, "BTC", None),
        ("narrow rise", narrow, "BTC", None),
        ("wide rise", wide, "BTC", "BTC"),
        ("wide fall", falling, "BTC", "BTC"),
        ("strict equality", boundary, "BTC", None),
        ("above cutoff", above, "BTC", "BTC"),
        ("oldest close included", (397.0,) + flat[1:], "BTC", "BTC"),
        ("earlier spike ignored", (600.0,) + flat, "BTC", None),
        ("scale unchanged", tuple(x / 8 for x in wide), "BTC", "BTC"),
    )
    for label, tail, original, expected in cases:
        history = dict.fromkeys("BNB BTC ETH SOL TAO XRP ZEC".split(), (400.0,) * 168)
        history["BTC"] = (400.0,) * (168 - len(tail)) + tail
        history["SOL"] = (400.0,) * 143 + wide
        actual = choose(history, original)
        assert actual == expected, (label, actual, expected)
    print(f"{len(cases)} synthetic decisions passed")


if __name__ == "__main__":
    check()
