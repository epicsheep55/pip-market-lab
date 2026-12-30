def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    if closes[-1] <= closes[0]:
        return None
    peak = closes[0]
    for close in closes:
        if close * 20 <= peak * 17:
            return None
        peak = max(peak, close)
    return original
