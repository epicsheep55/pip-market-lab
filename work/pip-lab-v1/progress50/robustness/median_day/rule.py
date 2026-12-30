def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    returns = sorted(
        (closes[i] - closes[i - 24]) / closes[i - 24]
        for i in range(47, 168, 24)
    )
    return original if returns[2] + returns[3] > 0 else None
