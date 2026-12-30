"""Identity checks for one ordered, anonymous synthetic market sample."""


def _label(value):
    return type(value) is int and value > 0


def validate(rows):
    """Reject conflicting observations without sorting or discarding any rows.

    The scan instant is used only as an event key. Freshness, time coverage
    and ballots are tested separately. A single asset may have several pools.
    """
    if type(rows) is not list:
        raise ValueError("expected a list of observations")
    previous_cycle = 0
    assets, seen_cycles, seen_events = set(), set(), set()
    pool_owner = {}
    for index, row in enumerate(rows):
        if type(row) is not dict or type(row.get("i")) is not int or row["i"] != index:
            raise ValueError("observation index must equal its original list position")
        asset, pool, cycle = row.get("asset"), row.get("pool"), row.get("cycle")
        if not all(_label(label) for label in (asset, pool, cycle)):
            raise ValueError("asset, pool and cycle labels must be positive integers")
        instant = row.get("at_ms")
        if type(instant) is not int:
            raise ValueError("missing or invalid event key")
        if cycle < previous_cycle:
            raise ValueError("cycle order reversed")
        if (asset, cycle) in seen_cycles or (asset, instant) in seen_events:
            raise ValueError("duplicate asset observation")
        # Compare against earlier rows only. A self-pair alone fails market().
        if asset in pool_owner or pool in assets:
            raise ValueError("an identity changed between asset and pool roles")
        if pool in pool_owner and pool_owner[pool] != asset:
            raise ValueError("one pool assigned to different assets")
        assets.add(asset)
        pool_owner[pool] = asset
        seen_cycles.add((asset, cycle))
        seen_events.add((asset, instant))
        previous_cycle = cycle


def market(row):
    """Check only market identity. Passing cannot qualify the entire observation."""
    if type(row) is not dict:
        return False
    asset, pool = row.get("asset"), row.get("pool")
    return (_label(asset) and _label(pool) and asset != pool
            and row.get("dex") == "pumpswap"
            and all(row.get(key) is True for key in
                    ("confirmed", "source", "same_mint", "same_pool", "covered")))
