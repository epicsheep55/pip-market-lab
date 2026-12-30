def choose(history, original):
    best = None
    for ticker in sorted(history):
        prices = history[ticker]
        if prices[-1] >= prices[-7]:
            continue
        first = sum(prices[-150:-102]) / 48
        middle = sum(prices[-102:-54]) / 48
        last = sum(prices[-54:-6]) / 48
        if first < middle < last < prices[-1]:
            candidate = (prices[-1] / prices[-7], ticker)
            if best is None or candidate < best:
                best = candidate
    return None if best is None else best[1]
