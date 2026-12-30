def choose(history, original):
    day = {s: history[s][-1] / history[s][-25] for s in history}
    recent = {s: history[s][-1] / history[s][-7] for s in history}
    middle = len(history) // 2
    market_day = sorted(day[s] for s in history)[middle]
    market_recent = sorted(recent[s] for s in history)[middle]
    eligible = [
        (day[s], s) for s in history
        if day[s] < market_day and recent[s] > max(1.0, market_recent)
    ]
    return min(eligible)[1] if eligible else None
