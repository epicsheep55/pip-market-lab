"""Exact counts and zero-based ranks of eligible schedules, before funding."""
from bisect import bisect_right


class _Schedules:
    __slots__ = ("total", "_levels")

    def __init__(self, total, levels):
        self.total = total
        self._levels = levels

    def unrank(self, rank):
        if not isinstance(rank, int) or not 0 <= rank < self.total:
            raise ValueError("schedule rank out of bounds")
        path = []
        for ends, indices in self._levels:
            # Later first decisions come first. The remaining rank already
            # falls within the compatible suffix of the next purchase level.
            slot = bisect_right(ends, rank)
            path.append(indices[slot])
            if slot:
                rank -= ends[slot - 1]
        return tuple(path)


def build(rows, selected, design):
    if design not in ("count", "ordered"):
        raise ValueError("unknown design")
    n = len(rows)
    times = [r["decision"] for r in rows]
    if any(a > b for a, b in zip(times, times[1:])):
        raise ValueError("unsorted decisions")
    if any(not t or r["exit"] <= t for t, r in zip(times, rows)):
        raise ValueError("invalid sale interval")
    following = [bisect_right(times, r["exit"]) for r in rows]
    ordered = design == "ordered"
    labels = [(r["decision"][:7], r["symbol"]) for r in rows] if ordered else None
    # At the end of the target sequence, every suffix admits the empty path.
    tail = [1] * (n + 1)
    levels = []
    for target in reversed(selected):
        label = (target["decision"][:7], target["symbol"]) if ordered else None
        counts = [0] * (n + 1)
        ends, indices = [], []
        for i in range(n - 1, -1, -1):
            skip = counts[i + 1]
            take = tail[following[i]] if not ordered or labels[i] == label else 0
            counts[i] = skip + take
            if take:
                ends.append(counts[i])
                indices.append(i)
        levels.append((ends, indices))
        tail = counts
    return _Schedules(tail[0], levels[::-1])
