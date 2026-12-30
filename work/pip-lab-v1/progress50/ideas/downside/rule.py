def choose(history, original):
    winner = None
    best = 0.0
    for ticker in sorted(history):
        closes = history[ticker]
        gain = closes[-1] / closes[-25] - 1.0
        squared_losses = 0.0
        for i in range(-24, 0):
            loss = max(0.0, 1.0 - closes[i] / closes[i - 1])
            squared_losses += loss * loss
        score = gain - squared_losses ** 0.5
        if score > best:
            winner = ticker
            best = score
    return winner
