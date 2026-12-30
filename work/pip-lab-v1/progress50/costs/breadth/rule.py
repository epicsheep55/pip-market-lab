def choose(history, original):
    if original is None or original not in history or len(history) != 7:
        return None
    peers = 0
    for ticker in history:
        closes = history[ticker]
        if closes is None or len(closes) != 168:
            return None
        clears = 200 * closes[-1] > 201 * closes[-25]
        if ticker == original:
            if not clears:
                return None
        elif clears:
            peers += 1
    return original if peers >= 3 else None
