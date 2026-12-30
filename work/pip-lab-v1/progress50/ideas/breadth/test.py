from rule import choose


NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def path(start, middle, end):
    # Last close at index 167. Nearby bars deliberately carry unrelated values.
    closes = [13.0] * 168
    closes[143], closes[155], closes[167] = map(float, (start, middle, end))
    return tuple(closes)


def check():
    count = 0

    def expect(history, result, original=None):
        nonlocal count
        actual = choose(history, original)
        if actual != result:
            raise AssertionError((count, actual, result))
        count += 1

    flat = (1.0,) * 168
    rise = tuple(float(i) for i in range(1, 169))
    fall = rise[::-1]
    expect(dict.fromkeys(NAMES, flat), None, "ETH")
    expect(dict.fromkeys(NAMES, rise), "BNB")
    expect(dict.fromkeys(NAMES, fall), None)
    expect(dict.fromkeys(reversed(NAMES), rise), "BNB", "ZEC")

    both = path(100, 101, 103)
    first = path(100, 200, 199)
    second = path(100, 99, 200)
    split = dict(zip(NAMES, [first] * 3 + [both] + [second] * 3))
    expect(split, "SOL", "ETH")
    expect({**split, "BNB": flat}, None)
    expect({**split, "ZEC": flat}, None)
    expect({**split, "SOL": path(100, 100, 200)}, None)
    expect({**split, "SOL": path(100, 200, 200)}, None)

    ranked = dict.fromkeys(NAMES, both)
    ranked["BNB"] = path(100, 150, 153)
    ranked["BTC"] = path(100, 102, 153)
    ranked["ETH"] = path(100, 110, 121)
    expect(ranked, "ETH", "BNB")
    expect({**ranked, "XRP": path(1, 2, 4)}, "XRP")
    expect({**ranked, "SOL": path(200, 220, 242)}, "ETH")
    print(f"{count} directed checks passed")

    # Each rise doubles the close. Every other interval stays flat.
    # Independent oracle uses set intersection and alphabetical order.
    patterns = [
        {name for i, name in enumerate(NAMES) if mask & (1 << i)}
        for mask in range(128)
    ]
    examples = {
        (a, b): path(1, 2 ** a, 2 ** (a + b))
        for a in (False, True)
        for b in (False, True)
    }
    directed = count
    accepted = 0
    for early in patterns:
        for late in patterns:
            history = {name: examples[name in early, name in late] for name in NAMES}
            expected = None
            if len(early) >= 4 and len(late) >= 4:
                expected = min(early & late)
                accepted += 1
            expect(history, expected)
    if accepted != 4096:
        raise AssertionError(accepted)
    print(f"{count - directed} masks passed, {accepted} nominated, {count - directed - accepted} skipped")
    print(f"{count} total passed")


if __name__ == "__main__":
    check()
