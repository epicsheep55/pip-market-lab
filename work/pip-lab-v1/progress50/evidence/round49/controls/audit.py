"""Check anonymous ordinals and find exact prior occurrences in scanner order."""
from decimal import Decimal


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _positive(value):
    return type(value) is int and value > 0


def key(row):
    """Return the exact asset, pool and integer principal without coercion."""
    _require(type(row) is dict, "Expected a record")
    asset, pool, amount = row.get("asset"), row.get("pool"), row.get("principal")
    _require(_positive(asset) and _positive(pool) and asset != pool, "Invalid anonymous identity")
    _require(_positive(amount) and amount <= 1_000_000, "Invalid principal")
    return asset, pool, amount


def _instant(value):
    _require(type(value) in (int, Decimal, float), "Missing or invalid instant")
    t = Decimal(str(value)) if type(value) is float else value
    _require((type(t) is int or t.is_finite()) and t > 0, "Invalid instant")
    return t


def validate(rows):
    """Require one ordinal namespace for assets and pools, assigning asset first."""
    _require(type(rows) is list, "Expected a list of reviewed records")
    roles, owners, cycles, times = {}, {}, set(), set()
    last_cycle = last_at = 0
    for i, row in enumerate(rows):
        asset, pool, _ = key(row)
        _require(type(row.get("i")) is int and row["i"] == i, "Missing or reordered index")
        cycle, at = row.get("cycle"), _instant(row.get("at"))
        _require(_positive(cycle) and cycle >= last_cycle and at >= last_at, "Invalid scanner order")
        for value, role in ((asset, "asset"), (pool, "pool")):
            if value not in roles:
                _require(value == len(roles) + 1, "Nonconsecutive first appearance")
                roles[value] = role
            _require(roles[value] == role, "Ordinal changed role")
        _require(owners.setdefault(pool, asset) == asset, "Pool assigned to another asset")
        _require((asset, cycle) not in cycles and (asset, at) not in times,
                 "Repeated asset in one cycle or at one instant")
        cycles.add((asset, cycle))
        times.add((asset, at))
        last_cycle, last_at = cycle, at


def index(rows):
    """For each row return the preceding index with the same key, or None."""
    validate(rows)
    prior, previous = [], {}
    for i, row in enumerate(rows):
        identity = key(row)
        prior.append(previous.get(identity))
        previous[identity] = i
    return prior
