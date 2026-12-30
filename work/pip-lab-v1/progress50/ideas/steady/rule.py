def choose(history, original):
    daily = {name: history[name][-1] / history[name][-25] - 1 for name in history}
    median = sorted(daily[name] for name in daily)[3]
    best = None
    for name in history:
        if daily[name] <= 0 or daily[name] <= median:
            continue
        closes = history[name]
        changes = [closes[i] / closes[i - 1] - 1 for i in range(-24, 0)]
        mean = sum(changes) / 24
        variance = sum((change - mean) ** 2 for change in changes) / 24
        candidate = (variance, name)
        if best is None or candidate < best:
            best = candidate
    return best[1] if best is not None else None
