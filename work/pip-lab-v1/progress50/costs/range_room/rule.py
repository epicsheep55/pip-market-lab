def choose(history, original):
    if original is None:
        return None
    closes = history[original][-25:]
    changes = sorted(abs(b - a) for a, b in zip(closes, closes[1:]))
    median_change = (changes[11] + changes[12]) / 2
    threshold = 4 * median_change + 0.005 * closes[-1]
    return original if max(closes) - min(closes) > threshold else None
