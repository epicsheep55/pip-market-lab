"""First matching anonymous row. No source reads, review clock or live authority.

Adapted from round 29 discovery, identity, votes, freshness and selection.
The caller binds the complete original snapshot and rechecks the selected row
at review. Expiration must withhold that result without seeking a replacement.
"""

_FLAGS = {"confirmed", "source", "covered", "same_mint", "same_pool", "veto"}
_FIELDS = _FLAGS | {"i", "cycle", "asset", "pool", "dex", "votes",
                    "at_ms", "market_ms", "migration_ms"}
_ROLES = {"MIGRATION", "RUG_GUARD", "MACRO_CHIEF"}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _positive(n):
    return type(n) is int and 0 < n < 2**53


def _agreed(votes):
    _require(type(votes) is list and len(votes) == len(_ROLES), "Incomplete required ballot")
    remaining = _ROLES.copy()
    approved = True
    for vote in votes:
        _require(type(vote) is dict and vote.keys() == {"agent", "vote"}, "Ambiguous vote")
        role, choice = vote["agent"], vote["vote"]
        _require(type(role) is str and role in remaining, "Unknown or repeated voter")
        _require(type(choice) is str and choice in ("YES", "NO", "ABSTAIN"), "Invalid choice")
        remaining.remove(role)
        if choice != "YES":
            approved = False
    return approved


def validate(rows):
    """Select by original index. Validate the entire input, including later rows."""
    _require(type(rows) is list and rows, "Missing observations")
    seen_cycles, seen_times, assets, owners = set(), set(), set(), {}
    first = None
    last_time = last_cycle = 0
    for index, row in enumerate(rows):
        _require(type(row) is dict and row.keys() == _FIELDS, "Unexpected observation fields")
        _require(type(row["i"]) is int and row["i"] == index, "Skipped or reordered record")
        _require(all(type(row[k]) is bool for k in _FLAGS), "Missing boolean evidence")
        asset, pool, cycle, at = (row[k] for k in ("asset", "pool", "cycle", "at_ms"))
        _require(all(map(_positive, (asset, pool, cycle, at))), "Invalid label or clock")
        _require(at >= last_time and cycle >= last_cycle, "Scanner order changed")
        _require((cycle, asset) not in seen_cycles and (at, asset) not in seen_times,
                 "Duplicate asset observation")
        _require(asset not in owners and pool not in assets and owners.get(pool, asset) == asset,
                 "Conflicting market identity")
        seen_cycles.add((cycle, asset))
        seen_times.add((at, asset))
        assets.add(asset)
        owners[pool] = asset
        last_time, last_cycle = at, cycle

        dex = row["dex"]
        _require(type(dex) is str and dex and dex.strip() == dex, "Invalid venue")
        clocks = row["market_ms"], row["migration_ms"]
        _require(all(t is None or _positive(t) for t in clocks), "Invalid source clock")
        fresh = all(t is not None and 0 <= at - t <= 90_000 for t in clocks)
        ballot = _agreed(row["votes"])
        market = (asset != pool and dex == "pumpswap"
                  and all(row[k] for k in _FLAGS - {"veto"}))
        if first is None and market and fresh and ballot and not row["veto"]:
            first = row
    _require(first is not None, "No qualifying observation")
    return first


def example():
    """Invented two-cycle case, evaluated separately at review time 1,000 seconds."""
    rows = []
    for i, at in enumerate((920_000, 1_000_000)):
        votes = [dict(agent=role, vote="NO" if i == 0 and role == "MACRO_CHIEF" else "YES")
                 for role in ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")]
        rows.append(dict(i=i, at_ms=at, cycle=i+1, asset=1, pool=2, dex="pumpswap",
                         market_ms=910_000, migration_ms=910_000, confirmed=True,
                         source=True, same_mint=True, same_pool=True, covered=True,
                         votes=votes, veto=i == 0))
    return rows
