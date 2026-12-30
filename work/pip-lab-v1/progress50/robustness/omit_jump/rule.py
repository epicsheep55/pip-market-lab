def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    # All 167 gross returns telescope. Removing the largest divides it out.
    full = closes[-1] / closes[0]
    largest = max(closes[i] / closes[i - 1] for i in range(1, len(closes)))
    return original if full > largest else None
