from rule import choose


def synthetic(signs):
    closes = [100.0] * (168 - len(signs))
    for sign in signs:
        closes.append(closes[-6] + {"-": -1, "0": 0, "+": 1}[sign])
    return tuple(closes)


rise = tuple(float(x) for x in range(1, 169))
cases = [
    ("absent", None, rise, None),
    ("flat", "ETH", (100.0,) * 168, None),
    ("rise", "BTC", rise, "BTC"),
    ("fall", "XRP", rise[::-1], None),
    ("one switch", "BNB", synthetic("------++++++"), "BNB"),
    ("latest negative", "SOL", synthetic("++++++------"), None),
    ("latest zero", "ZEC", synthetic("+++++++++++0"), None),
    ("zeros between signs", "ETH", synthetic("----0000++++"), "ETH"),
    ("zeros in one run", "TAO", synthetic("++00++00++0+"), "TAO"),
    ("only latest moves", "ETH", synthetic("00000000000+"), "ETH"),
    ("two switches", "SOL", synthetic("+-----++++++"), None),
    ("two across zeros", "BTC", synthetic("+++++0--0+++"), None),
    ("outside window", "XRP", synthetic("+------++++++"), "XRP"),
]
for name, original, closes, expected in cases:
    history = {ticker: rise for ticker in "BNB BTC ETH SOL TAO XRP ZEC".split()}
    if original is not None:
        history[original] = closes
    actual = choose(history, original)
    assert actual == expected, (name, actual, expected)
print(f"{len(cases)}/{len(cases)} synthetic nominations passed")
