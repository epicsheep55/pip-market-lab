"""Audit complete hourly 168-hour windows by changes in exit membership."""
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, InvalidOperation, localcontext


HOUR = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
WIDTH = 168


def _money(value):
    try:
        n = D(value)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid settlement amount") from exc
    if not n.is_finite():
        raise ValueError("Nonfinite settlement")
    return n


def _stamp(value):
    return value.strftime("%Y-%m-%dT%H:00Z")


def _case(key, case, best):
    hold, window, feed, micro = key
    if window not in ("full", "restart") or hold not in ("24", "48", "72"):
        raise ValueError("Invalid calendar or hold")
    start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=timezone.utc)
    hours = (END - start) // HOUR
    last = hours - WIDTH
    exits, prefix = [], [D(0)]
    changes = {0, last + 1}
    for row in case["sales"]:
        source = dict(window=window, feed=feed, micro=micro)
        if any(row.get(field, value) != value for field, value in source.items()):
            raise ValueError("Wrong ledger")
        t = row.get("exit")
        if not isinstance(t, str) or len(t) != 17 or not t.endswith(":00Z"):
            raise ValueError("Missing exit hour")
        hour = (datetime.fromisoformat(t) - start) // HOUR
        if not 0 <= hour < hours or (exits and exits[-1] >= hour):
            raise ValueError("Invalid chronological exit")
        debit, credit, net = (_money(row.get(k)) for k in ("debit", "credit", "net"))
        if debit <= 0 or credit < 0 or credit - debit != net:
            raise ValueError("Inconsistent realized sale")
        exits.append(hour)
        prefix.append(prefix[-1] + net)
        # For integer starts s, s <= hour < s + 168 iff hour-167 <= s <= hour.
        changes.update((max(0, hour - WIDTH + 1), min(last + 1, hour + 1)))
    account = case["account"]
    if (int(account["sales"]) != len(exits) or int(account["missing"]) or int(account["unresolved"])
            or _money(case["cash"]) != D(8) + prefix[-1]):
        raise ValueError("Unresolved or mismatched account")

    # Each interval of start labels between consecutive events has one sale set.
    bounds = sorted(changes)
    spans = []
    for a, b in zip(bounds, bounds[1:]):
        i = bisect_left(exits, a)
        j = bisect_left(exits, a + WIDTH)
        # Distinct empty gaps all represent the same empty set of sales.
        spans.append((a, b, j-i, prefix[j]-prefix[i], (i, j) if j > i else (0, 0)))
    maximum = max(row[3] for row in spans)
    top = [row for row in spans if row[3] == maximum]
    ties = sum(b-a for a, b, *_ in top)
    first, latest = top[0][0], top[-1][1]-1
    sets = {row[4] for row in top}
    if (_money(best["net"]) != maximum or int(best["ties"]) != ties or int(best["count"]) != top[0][2]
            or best["start"] != _stamp(start + first * HOUR)
            or best["end"] != _stamp(start + (first + WIDTH) * HOUR)):
        raise ValueError("Selected maximum, membership, tie count or endpoints disagree")

    gap = max(((lo, hi) for lo, hi in zip([0] + [t+1 for t in exits], exits + [hours])),
              key=lambda x: x[1] - x[0])
    empty = sum(b-a for a, b, n, *_ in spans if n == 0)
    one = sum(b-a for a, b, n, *_ in spans if n == 1)
    membership = sum((b-a)*n for a, b, n, *_ in spans)
    if (membership != sum(min(last, t)-max(0, t-WIDTH+1)+1 for t in exits)
            or sum(b-a for a, b, *_ in spans) != last+1):
        raise ValueError("Window support mismatch")
    return dict(windows=last+1, empty=empty, one=one, multiple=last+1-empty-one,
                sales=len(exits), memberships=membership, distinct_sets=len({r[4] for r in spans}),
                best_starts=ties, best_sets=len(sets), repeated_best_starts=ties-len(sets),
                best_min_sales=min(r[2] for r in top), best_max_sales=max(r[2] for r in top),
                first_best=_stamp(start+first*HOUR), last_best=_stamp(start+latest*HOUR),
                first_edge=first == 0, last_edge=latest == last,
                first_count=spans[0][2], last_count=spans[-1][2],
                first_net=format(spans[0][3], "f"), last_net=format(spans[-1][3], "f"),
                longest_gap_hours=gap[1]-gap[0], gap_start=_stamp(start+gap[0]*HOUR),
                gap_end=_stamp(start+gap[1]*HOUR), positive=maximum > 0)


def analyze(cases, best):
    if cases.keys() != best.keys():
        raise ValueError("Missing best window")
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(key): _case(key, cases[key], best[key]) for key in sorted(cases)}
