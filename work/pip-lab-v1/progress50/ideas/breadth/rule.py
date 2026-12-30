def choose(history, original):
    first_up = second_up = 0
    candidates = []
    for ticker in history:
        closes = history[ticker]
        start, middle, end = closes[-25], closes[-13], closes[-1]
        first_up += middle > start
        second_up += end > middle
        if start < middle < end:
            weaker = min(middle / start, end / middle)
            candidates += [(-weaker, ticker)]
    if 2 * min(first_up, second_up) <= len(history) or not candidates:
        return None
    return min(candidates)[1]
