def choose(history, original):
    reversals = 0
    best = None
    best_ratio = 0.0
    for ticker in sorted(history):
        prices = history[ticker]
        start, middle, last = prices[-13], prices[-7], prices[-1]
        if start > middle < last:
            reversals += 1
            if last >= start and last / start > best_ratio:
                best = ticker
                best_ratio = last / start
    return best if reversals >= 4 else None
