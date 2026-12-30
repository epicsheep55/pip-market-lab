from rule import choose


def ending(*prices):
    return (256.0,) * (168 - len(prices)) + tuple(map(float, prices))


tickers = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
flat = ending()
rise = ending(320)
fall = ending(224)
gentler = ending(272, 289)


def market(default=flat, **changes):
    return {ticker: changes.get(ticker, default) for ticker in tickers}


checks = [
    ("flat", market(), "BTC", None),
    ("sole rise", market(XRP=rise), None, "XRP"),
    ("least bad still falls", market(fall, ETH=ending(252)), None, None),
    ("zero beats losers", market(fall, ETH=flat), "ETH", None),
    ("equal gains", market(rise), None, None),
    ("beat only three peers", market(BNB=rise, BTC=rise, ETH=rise, SOL=rise), None, None),
    ("beat four peers", market(BNB=rise, BTC=rise, SOL=gentler), "BNB", "SOL"),
    ("median gain excluded", market(gentler, BNB=rise), "SOL", "BNB"),
    ("upside spikes count", market(BNB=rise, XRP=gentler), None, "XRP"),
    ("downside counts", market(BNB=ending(320, 280), ETH=rise), None, "ETH"),
    ("alphabetical tie", market(TAO=gentler, ZEC=gentler), "ZEC", "TAO"),
    ("price scale", market(BNB=rise, SOL=tuple(8 * p for p in gentler)), None, "SOL"),
    ("gain at first hour", market(ETH=ending(*([320] * 24))), None, "ETH"),
    ("gain before window ignored", market(ETH=ending(*([320] * 25))), None, None),
]

for label, history, original, expected in checks:
    assert tuple(history) == tickers
    assert all(len(series) == 168 and min(series) > 0 for series in history.values())
    actual = choose(history, original)
    assert actual == expected, (label, expected, actual)

print(f"{len(checks)} synthetic choices passed")
