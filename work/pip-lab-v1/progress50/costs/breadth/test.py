from rule import choose


tickers = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def panel(*last):
    # Only the close exactly 24 hours before the latest is 200.
    return {name: (198.0,) * 143 + (200.0,) + (199.0,) * 23 + (price,)
            for name, price in zip(tickers, last, strict=True)}


up = panel(*([202.0] * 7))
flat = dict.fromkeys(tickers, (200.0,) * 168)
down = panel(*([197.0] * 7))
three = panel(202.0, 202.0, 202.0, 202.0, 200.5, 200.0, 199.0)
two = panel(202.0, 202.0, 200.5, 202.0, 200.5, 200.0, 199.0)
boundary = panel(202.0, 202.0, 201.0, 202.0, 200.5, 200.0, 199.0)
missing = {name: prices for name, prices in up.items() if name != "ZEC"}
cases = (
    ("no nomination", up, None, None),
    ("flat", flat, "SOL", None),
    ("rise", up, "SOL", "SOL"),
    ("fall", down, "SOL", None),
    ("missing peer", missing, "SOL", None),
    ("short peer", up | {"ZEC": up["ZEC"][1:]}, "SOL", None),
    ("missing original", missing, "ZEC", None),
    ("exactly three peers", three, "SOL", "SOL"),
    ("only two peers", two, "SOL", None),
    ("weak original", three, "TAO", None),
    ("peer at 50 bp", boundary, "SOL", None),
    ("original at 50 bp", boundary, "ETH", None),
    ("just above 50 bp", three | {"SOL": three["SOL"][:-1] + (201.001,)}, "SOL", "SOL"),
    ("last ticker nominated", up, "ZEC", "ZEC"),
)
for label, history, original, expected in cases:
    result = choose(history, original)
    if result != expected:
        raise AssertionError((label, result, expected))
print(f"{len(cases)}/{len(cases)} synthetic checks passed")
