def choose(history, original):
    if original is None:
        return None
    closes = history[original][-25:]
    for start in (0, 12):
        net = closes[start + 12] - closes[start]
        travel = sum(abs(closes[i + 1] - closes[i]) for i in range(start, start + 12))
        if 3 * net <= travel:
            return None
    return original
