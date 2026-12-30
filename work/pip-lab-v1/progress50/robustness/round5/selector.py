def order(rows):
    """Rank eligible symbols before any size or last-sale exclusions."""
    if rows is None or len(rows) != 7:
        return ()
    rising = sum(rows[s][1] > 0 for s in rows)
    if rising >= 5:
        scores = [(-rows[s][1], s) for s in rows
                  if rows[s][0] > 0 and rows[s][1] > 0]
    elif rising <= 2:
        scores = [(rows[s][3], s) for s in rows
                  if rows[s][3] < -1.75 and rows[s][2] < 0.4]
    else:
        return ()
    return tuple(s for _, s in sorted(scores))


def choose(ordered, blocked, last):
    """Select once from the original order, without changing either input."""
    for symbol in ordered:
        if symbol is not None and symbol not in blocked and symbol != last:
            return symbol
    return None
