"""One-way, aggregate-only projection for an offline workbench.

It accepts no commands. It must never be used as a market or execution input.
"""
from screen import MAX_ROWS, MAX_TIME, _int, _name

SCHEMA = "pip.breadth.research.1"
COUNTS = ("input", "fresh", "pairs", "eligible", "assets", "waiting", "selected")
REASONS = frozenset("identity source paused time older conflict duplicate catalog amounts "
                    "cross spread turnover minimum depth classification alias cooldown budget capacity".split())


def card(result, snapshot_at, display_at, origin):
    """Origin must always be explicitly set. No identifiers pass to a dashboard."""
    if (type(origin) is not str or origin not in ("invented", "historical")
            or not _int(snapshot_at, MAX_TIME) or not _int(display_at, MAX_TIME)
            or display_at < snapshot_at or type(result) is not dict
            or set(result) != {"counts", "rejects", "shortlist", "used", "research_only"}
            or result.get("research_only") is not True):
        raise ValueError("unsupported research record")
    c, r, u, picks = (result[k] for k in ("counts", "rejects", "used", "shortlist"))
    if (type(c) is not dict or set(c) != set(COUNTS)
            or any(not _int(x, MAX_ROWS, 0) for x in c.values())
            or any(c[low] > c[high] for high, low in zip(COUNTS, COUNTS[1:]))
            or type(r) is not dict or not set(r) <= REASONS
            or any(not _int(x, MAX_ROWS) for x in r.values())
            or sum(r.values()) + c["selected"] != c["input"]
            or type(u) is not dict or len(u) > MAX_ROWS
            or any(not _name(k) or not _int(x, MAX_ROWS, 0) for k, x in u.items())
            or sum(u.values()) != c["selected"]
            or type(picks) is not list or len(picks) != c["selected"]):
        raise ValueError("inconsistent intake")
    stages = (("identity", "source", "paused", "time"),
              ("older", "duplicate"),
              ("catalog", "amounts", "cross", "spread", "turnover", "minimum", "depth"),
              ("classification", "alias"), ("cooldown",), ("budget", "capacity"))
    # Equal-time contradictions are counted as all rows in a conflicting set.
    # Each such set loses all but one row before the unique-pair count, then
    # the pair itself before eligible. Bound the possible number of sets.
    delta = [c[before]-c[after]-sum(r.get(reason, 0) for reason in reasons)
             for before,after,reasons in zip(COUNTS, COUNTS[1:], stages)]
    conflicts = r.get("conflict", 0)
    if (any(delta[i] != 0 for i in (0, 3, 4, 5)) or delta[1]+delta[2] != conflicts
            or (conflicts == 0 and (delta[1] or delta[2]))
            or (conflicts and not 1 <= delta[2] <= conflicts//2)):
        raise ValueError("inconsistent exclusions")
    use = {k: 0 for k in u}
    ids = set()
    for p in picks:
        if (type(p) is not dict or set(p) != {"venue","asset","pair","group","at"}
                or any(not _name(p[k]) for k in ("venue","asset","pair","group"))
                or p["venue"] not in u or p["asset"] in ids
                or not _int(p["at"], MAX_TIME) or not 0 <= snapshot_at-p["at"] <= 60):
            raise ValueError("malformed research shortlist")
        use[p["venue"]] += 1
        ids.add(p["asset"])
    if use != u:
        raise ValueError("counts by source")
    return dict(schema=SCHEMA, origin=origin, snapshot_at=snapshot_at,
                age_seconds=display_at-snapshot_at, research_only=True,
                counts={key:c[key] for key in COUNTS}, rejects=dict(sorted(r.items())),
                providers_seen=len(u), providers_with_selection=sum(int(x>0) for x in u.values()))
