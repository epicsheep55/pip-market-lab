def choose(history, original):
    if original is None:
        return None
    start = history[original][-25]
    end = history[original][-1]
    if end <= start:
        return None
    for ticker in history:
        if ticker == original:
            continue
        peer = history[ticker]
        # end/start > peer_end/peer_start + 1/200
        if 200 * end * peer[-25] <= (200 * peer[-1] + peer[-25]) * start:
            return None
    return original
