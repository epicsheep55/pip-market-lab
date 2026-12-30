def choose(history, original):
    if original is None:
        return None
    closes = history[original]
    prior = sorted(closes[-25:-1])
    median = (prior[11] + prior[12]) / 2.0
    return original if median < closes[-1] <= 1.05 * median else None
