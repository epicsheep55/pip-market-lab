def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    if closes[-1] <= closes[-7]:
        return None
    previous = None
    switches = 0
    for end in range(-12, 0):
        if closes[end] == closes[end - 6]:
            continue
        up = closes[end] > closes[end - 6]
        if previous is not None and up != previous:
            switches += 1
        previous = up
    return original if switches <= 1 else None
