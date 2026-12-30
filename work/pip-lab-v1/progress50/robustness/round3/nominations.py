def rank_without(rows, omitted):
    """Select once among six symbols from a complete seven-symbol review."""
    if rows is None or len(rows) != 7 or omitted not in rows:
        return None
    if any(rows[s] is None or len(rows[s]) != 4 or None in rows[s] for s in rows):
        return None
    eligible = [s for s in rows if s != omitted]
    rising = sum(rows[s][1] > 0 for s in eligible)
    if rising >= 4:
        picks = [(-rows[s][1], s) for s in eligible
                 if rows[s][0] > 0 and rows[s][1] > 0]
    elif rising <= 2:
        picks = [(rows[s][3], s) for s in eligible
                 if rows[s][3] < -1.75 and rows[s][2] < 0.4]
    else:
        return None
    return min(picks)[1] if picks else None
