def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    return original if 200 * closes[-1] > 201 * closes[-7] else None
