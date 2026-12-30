def choose(history, original):
    if original is None:
        return None
    closes = history[original][-4:]
    last = closes[-1]
    if last > closes[-2] and last * 10_000 > max(closes) * 9_950:
        return original
    return None
