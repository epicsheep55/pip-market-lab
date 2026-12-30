def choose(history, original):
    if original is None or history[original][-1] <= history[original][-73]:
        return None
    for end in (-49, -25, -1):
        advances = sum(
            history[peer][end] > history[peer][end - 24]
            for peer in history if peer != original
        )
        if advances < 4:
            return None
    return original
