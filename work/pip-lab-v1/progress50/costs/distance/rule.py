def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    large = 0
    for end in range(-1, -121, -24):
        prior = closes[end - 24]
        current = closes[end]
        if 100 * current > 101 * prior or 100 * current < 99 * prior:
            large += 1
    return original if large >= 3 else None
