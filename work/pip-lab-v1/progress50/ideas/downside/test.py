from rule import choose


def series(*tail):
    return (128.0,) * (168 - len(tail)) + tuple(float(value) for value in tail)


symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
rise = tuple(float(i) for i in range(1, 169))
fall = rise[::-1]
cases = [
    ("flat", None, None, {}),
    ("rise", "ETH", None, {"ETH": rise}),
    ("fall", None, "BTC", {"BTC": fall}),
    ("positive jump, zero downside", "XRP", None, {"XRP": series(144)}),
    ("rejection despite gain", None, "SOL", {"SOL": series(112, 140)}),
    ("score exactly zero", None, "SOL", {"SOL": series(112, 144)}),
    ("score above zero", "SOL", None, {"SOL": series(112, 145)}),
    ("two losses below cutoff", None, None, {"TAO": series(112, 98, 150)}),
    ("two losses above cutoff", "TAO", None, {"TAO": series(112, 98, 151)}),
    ("smaller gain wins", "ZEC", "BTC", {"BTC": series(112, 160), "ZEC": series(148)}),
    ("tie across different paths", "BNB", "ZEC", {"ZEC": series(144), "BNB": series(112, 160)}),
    ("first loss included", None, None, {"ETH": series(112, *([144] * 23))}),
    ("last loss included", None, None, {"ETH": series(160, 140)}),
    ("earlier loss ignored", "ETH", "BTC", {"ETH": series(256, *([128] * 24), 144)}),
    ("rescaled tie", "BTC", "XRP", {"BTC": rise, "XRP": tuple(2 * v for v in rise)}),
]

for label, expected, original, changes in cases:
    observations = dict.fromkeys(symbols, series())
    observations.update(changes)
    assert all(len(values) == 168 and min(values) > 0 for values in observations.values())
    before = observations.copy()
    result = choose(observations, original)
    assert result == expected, (label, expected, result)
    assert observations == before, label
print(f"{len(cases)}/{len(cases)} synthetic decisions passed")
