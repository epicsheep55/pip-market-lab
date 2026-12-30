def choose(history, original):
    if original is None:
        return None
    closes = history[original][-49:]
    if closes[-1] <= closes[0]:
        return None
    gains = sorted(b - a for a, b in zip(closes, closes[1:]) if b > a)
    if 2 * sum(gains[-3:]) <= sum(gains):
        return original
    return None
