from math import nextafter

from rule import choose


def sample(prior, latest, older=100.0):
    return (older,) * 143 + prior + (latest,)


flat = (100.0,) * 24
split = (90.0, 110.0) * 12
rise = tuple(100.0 + n / 10.0 for n in range(168))
cases = (
    ("absent original", rise, None, None),
    ("flat", (100.0,) * 168, "SOL", None),
    ("steady rise", rise, "BTC", "BTC"),
    ("steady fall", rise[::-1], "ETH", None),
    ("spike", sample(flat, 150.0), "BNB", None),
    ("just above median", sample(flat, nextafter(100.0, 101.0)), "XRP", "XRP"),
    ("upper limit", sample(flat, 105.0), "ZEC", "ZEC"),
    ("above limit", sample(flat, nextafter(105.0, 106.0)), "SOL", None),
    ("exclude latest", sample(split, 104.0), "TAO", "TAO"),
    ("exclude older", sample(split, 104.0, 1000.0), "TAO", "TAO"),
    ("at split median", sample(split, 100.0), "SOL", None),
    ("prior outlier", sample((100.0,) * 23 + (500.0,), 102.0), "ETH", "ETH"),
)
for label, series, original, expected in cases:
    assert len(series) == 168
    history = dict.fromkeys(("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), rise)
    if original is not None:
        history[original] = series
    actual = choose(history, original)
    assert actual == expected, (label, expected, actual)
print(f"{len(cases)} synthetic checks passed")
