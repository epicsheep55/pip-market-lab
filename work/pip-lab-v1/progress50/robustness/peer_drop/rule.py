def choose(history, original):
    if original is None:
        return None
    candidate = history[original]
    if candidate[-1] <= candidate[-25]:
        return None
    peers = sorted(
        (history[name][-1] - history[name][-25]) / history[name][-25]
        for name in history if name != original
    )
    # Dropping the highest return gives the smallest five-peer mean.
    return original if sum(peers[:-1]) > 0 else None
