from rule import choose


names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def closes(a, b, c):
    # Each leg ends exactly at its anchor. Older closes cannot imply a prior fall.
    return (float(a),) * 156 + (float(b),) * 6 + (float(c),) * 6


flat = closes(100, 100, 100)
rise = closes(100, 110, 120)
fall = closes(100, 90, 80)
partial = closes(100, 90, 99)
even = closes(100, 90, 100)
gain = closes(100, 90, 102)
strong = closes(50, 48, 52)
cases = [
    ("flat", [flat] * 7, "BTC", None),
    ("rise", [rise] * 7, None, None),
    ("fall", [fall] * 7, "ETH", None),
    ("only three turn", [gain] * 3 + [flat] * 4, "BNB", None),
    ("separate majorities", [gain] + [fall] * 3 + [rise] * 3, None, None),
    ("no full recovery", [partial] * 7, "ETH", None),
    ("flat first leg", [gain] * 3 + [closes(100, 100, 110)] * 4, None, None),
    ("flat second leg", [gain] * 3 + [closes(100, 90, 90)] * 4, None, None),
    ("exact reclaim at four", [partial] * 3 + [even] + [flat] * 3, None, "SOL"),
    ("rank by ratio", [gain, strong, partial, even, rise, rise, rise], "TAO", "BTC"),
    ("tie", [partial, gain, gain, even, flat, flat, flat], "ETH", "BTC"),
    ("strongest has no dip", [rise, even, partial, partial, gain, fall, flat], None, "TAO"),
]

for label, paths, original, expected in cases:
    assert len(paths) == 7 and all(len(path) == 168 for path in paths)
    history = dict(zip(names, paths))
    actual = choose(history, original)
    assert actual == expected, (label, expected, actual)
print(f"{len(cases)}/{len(cases)} synthetic nominations matched")
