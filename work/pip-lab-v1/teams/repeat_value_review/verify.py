"""PIP-122. Pure integer counts from exact, already classified approval projections."""
from bisect import bisect_right
from fractions import Fraction


COLUMNS = ("pools approvals repeated groups short first_exact first_over eligible "
           "new_later new_short over_later over_short shared_only still_missing").split()


def _inspect(rows, low, high):
    if type(rows) is not list or not rows:
        raise ValueError("each pool needs a nonempty list")
    times, earliest, comparisons = [], {}, []
    previous_cycle = 0
    for i, row in enumerate(rows):
        if type(row) not in (list, tuple) or len(row) != 4:
            raise ValueError("expected four fields per approval")
        t, cycle, endpoint, value = row
        if type(t) is not Fraction or not 0 <= t < 10800 or (times and t <= times[-1]):
            raise ValueError("invalid or unordered decision time")
        if type(cycle) is not int or cycle <= previous_cycle:
            raise ValueError("invalid or unordered cycle")
        if type(value) is not str or value not in ("unknown", "low", "over"):
            raise ValueError("invalid comparison class")
        if endpoint is None:
            if value != "unknown":
                raise ValueError("missing endpoint for strict comparison")
        elif type(endpoint) is not Fraction or not low <= endpoint - t <= high:
            raise ValueError("invalid endpoint time")
        else:
            # All first visits reserve their endpoint, including unpriced visits.
            earliest.setdefault(endpoint, i)
        if value != "unknown":
            comparisons.append(i)
        times.append(t)
        previous_cycle = cycle

    heads = set()
    i = 0
    while i < len(times):
        heads.add(i)
        i = bisect_right(times, times[i] + 120, i + 1)
    out = dict.fromkeys(COLUMNS, 0)
    out.update(pools=1, approvals=len(times), repeated=int(len(times) > 1),
               groups=len(heads), short=len(times)-len(heads), first_exact=int(rows[0][3] != "unknown"),
               first_over=int(rows[0][3] == "over"))
    if out["repeated"] and not out["first_exact"]:
        out["eligible"] = 1
        chosen = next((k for k in comparisons if earliest[rows[k][2]] == k), None)
        if chosen is None:
            out["shared_only" if comparisons else "still_missing"] = 1
        else:
            which = "later" if chosen in heads else "short"
            out["new_" + which] = 1
            out["over_" + which] = int(rows[chosen][3] == "over")
    # Strict ordering permits an extrema check with no trimming of either edge.
    interior = times[0] >= 120 and times[-1] < 10680 and times[-1] + high < 10800
    return out, interior


def totals(pools, high):
    """Return all and whole-pool interior counts for one delay and one setup."""
    if type(high) is not int or high not in (1800, 3300) or type(pools) is not list:
        raise ValueError("expected a pool list and an allowed integer horizon")
    low = 900 if high == 1800 else 2700
    answer = {label: dict.fromkeys(COLUMNS, 0) for label in ("all", "interior")}
    for rows in pools:
        delta, interior = _inspect(rows, low, high)
        for name, value in delta.items():
            answer["all"][name] += value
            if interior:
                answer["interior"][name] += value
    return answer
