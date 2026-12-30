def choose(history, original):
    winner = None
    strongest = -1.0
    for ticker in sorted(history):
        closes = history[ticker]
        ceiling = max(closes[-27:-3])
        breakout, retest, confirmation = closes[-3:]
        if breakout <= ceiling or retest < ceiling or confirmation <= retest:
            continue
        if retest - ceiling > breakout - retest:
            continue
        rebound = (confirmation - retest) / retest
        if rebound > strongest:
            winner = ticker
            strongest = rebound
    return winner
