from itertools import product

from rule import choose


symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def anchors(start, turn, end):
    # Isolate the closes 24 and 6 hours before the last close.
    path = [float(end)] * 168
    path[143] = float(start)
    path[161] = float(turn)
    return tuple(path)


def market(common, **overrides):
    return {s: overrides.get(s, common) for s in symbols}


flat = (100.0,) * 168
rise = tuple(100.0 + i for i in range(168))
fall = rise[::-1]
bounce = anchors(100, 90, 95)
weak = anchors(100, 100, 96)
strong = anchors(100, 100, 104)
cases = [
    ("flat", market(flat), None, None),
    ("uniform rise", market(rise), "SOL", None),
    ("uniform fall", market(fall), None, None),
    ("laggard turns", market(flat, ETH=bounce), None, "ETH"),
    ("ignores original", market(flat, ETH=bounce), "TAO", "ETH"),
    ("day equal", market(flat, BTC=anchors(100, 90, 100)), None, None),
    ("day leader", market(flat, BTC=anchors(100, 90, 110)), None, None),
    ("falling slower", market(weak, ZEC=anchors(100, 92, 90)), None, None),
    ("flat against falling peers", market(weak, XRP=anchors(100, 90, 90)), None, None),
    ("rise trails peers", market(strong, SOL=anchors(100, 94, 95)), None, None),
    ("same six-hour rise", market(strong, SOL=anchors(100, 75, 78)), None, None),
    ("relative lag only", market(strong, BTC=anchors(100, 96, 102)), None, "BTC"),
    ("skip deeper fall", market(flat, BNB=anchors(100, 90, 85), ETH=bounce), None, "ETH"),
    ("rank remaining gap", market(flat, BTC=bounce, XRP=anchors(100, 89, 90)), None, "XRP"),
    ("equal day breaks alphabetically", market(flat, TAO=bounce, BNB=anchors(200, 185, 190)), None, "BNB"),
    ("ignore outlier", market(flat, BTC=bounce, SOL=anchors(100, 100, 500)), None, "BTC"),
]
for label, history, original, expected in cases:
    before = history.copy()
    actual = choose(history, original)
    assert actual == expected, (label, actual, expected)
    assert history == before, label
print(f"{len(cases)}/{len(cases)} synthetic cases passed, inputs unchanged")

# A second calculation uses strict counts of peers and exact cross-products.
profiles = ((100, 100), (90, 95), (94, 91), (103, 106))
series = {(t, e): anchors(100, t, e) for t, e in profiles}
checked = 0
for sample in product(profiles, repeat=7):
    nominations = []
    for s, (turn, end) in zip(symbols, sample):
        higher_day = sum(e > end for t, e in sample)
        lower_recent = sum(e * turn < end * t for t, e in sample)
        if higher_day >= 4 and lower_recent >= 4 and end > turn:
            nominations.append((end, s))
    expected = min(nominations)[1] if nominations else None
    history = {s: series[p] for s, p in zip(symbols, sample)}
    assert choose(history, None) == expected, sample
    checked += 1
print(f"{checked} synthetic peer-count comparisons matched")
