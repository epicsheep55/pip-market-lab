def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    if closes[-168] < closes[-73] < closes[-25] < closes[-7] < closes[-1]:
        return original
    return None
