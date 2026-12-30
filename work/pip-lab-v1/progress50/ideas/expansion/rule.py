def choose(history, original):
    winner = None
    best = 1.0
    for ticker in sorted(history):
        closes = history[ticker]
        older = closes[-19:-12]
        quiet = closes[-13:-6]
        high = max(quiet)
        width = high / min(quiet)
        if not 1.0 < width < max(older) / min(older):
            continue
        if closes[-1] / closes[-7] <= width:
            continue
        breakout = closes[-1] / high
        if breakout > best:
            winner = ticker
            best = breakout
    return winner
