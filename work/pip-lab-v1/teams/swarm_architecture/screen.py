"""Pure one-snapshot shortlist. Normalized invented/public observations only.

This module never fetches data, opens a session, generates votes or submits orders.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction
import re

MAX_ROWS = 100_000
MAX_TIME = 253_402_300_799
MAX_MONEY = 10**27
MAX_SLOTS = 10**9
NAME = re.compile(r"[A-Za-z0-9:_./-]{1,96}")
AMOUNTS = ("bid", "ask", "buy_depth", "sell_depth", "volume")


@dataclass(frozen=True, slots=True)
class Quote:
    venue: str
    pair: str
    at: int
    bid: int
    ask: int
    buy_depth: int
    sell_depth: int
    volume: int


@dataclass(frozen=True, slots=True)
class Market:
    asset: str
    group: str
    denomination: str
    minimum: int
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class Budget:
    slots: int
    blocked_until: int = 0
    denied: bool = False


def _name(value):
    return type(value) is str and NAME.fullmatch(value) is not None


def _int(value, high=MAX_MONEY, low=1):
    return type(value) is int and low <= value <= high


def _valid_budget(b):
    return (type(b) is Budget and _int(b.slots, MAX_SLOTS, 0)
            and _int(b.blocked_until, MAX_TIME, 0) and type(b.denied) is bool)


def _market(m):
    return (type(m) is Market and _name(m.asset) and _name(m.group)
            and type(m.denomination) is str and m.denomination in ("USD", "USDT", "USDC")
            and _int(m.minimum) and m.enabled is True)


def _equal(a, b):
    # The usual numeric equality accepts True == 1 and 1.0 == 1.
    for f in AMOUNTS:
        x, y = getattr(a, f), getattr(b, f)
        if type(x) is not type(y) or x != y:
            return False
    return True


def _reject(m, q, ticket):
    if not _market(m):
        return "catalog"
    if not all(_int(getattr(q, field)) for field in AMOUNTS):
        return "amounts"
    if q.bid >= q.ask:
        return "cross"
    if 20_000 * (q.ask - q.bid) > 20 * (q.ask + q.bid):
        return "spread"
    if q.volume < 1_000_000 * 1_000_000:
        return "turnover"
    if m.minimum > ticket:
        return "minimum"
    if min(q.buy_depth, q.sell_depth) < ticket:
        return "depth"
    return None


def _key(q):
    return (Fraction(q.ask - q.bid, q.ask + q.bid),
            -min(q.buy_depth, q.sell_depth), -q.volume, q.venue, q.pair)


def screen(quotes, catalog, providers, now, ticket=620000, capacity=12, last=None, turn=0):
    """Return a bounded shortlist and mutually exclusive rejection counts.

    The caller must retain previous conflicts and endpoint denials across calls.
    A canonical asset ID must come from an independently verified catalog.
    """
    if last is None:
        last = {}
    if (type(quotes) not in (tuple, list) or len(quotes) > MAX_ROWS
            or any(type(x) is not dict or len(x) > MAX_ROWS for x in (catalog, providers, last))
            or not _int(now, MAX_TIME) or not _int(ticket)
            or not _int(capacity, MAX_SLOTS, 0) or not _int(turn, MAX_SLOTS, 0)
            or any(not _name(k) or not _valid_budget(b) for k, b in providers.items())
            or any(not _name(k) or not _int(t, MAX_TIME) for k, t in last.items())):
        raise ValueError("bad snapshot inputs")
    rejected = Counter()
    latest = {}
    fresh = 0
    # Preserve the entire count at each latest timestamp, including discarded
    # duplicates, so a later conflict is charged consistently in any order.
    for q in quotes:
        if type(q) is not Quote or not (_name(q.venue) and _name(q.pair)):
            rejected["identity"] += 1
            continue
        b = providers.get(q.venue)
        if b is None:
            rejected["source"] += 1
            continue
        if b.denied or b.blocked_until > now or b.slots == 0:
            rejected["paused"] += 1
            continue
        if not _int(q.at, MAX_TIME) or not 0 <= now - q.at <= 60:
            rejected["time"] += 1
            continue
        fresh += 1
        key = q.venue, q.pair
        old = latest.get(key)
        if old is None:
            latest[key] = (q, 1, False)
        elif old[0].at < q.at:
            rejected["older"] += old[1]
            latest[key] = (q, 1, False)
        elif old[0].at > q.at:
            rejected["older"] += 1
        else:
            latest[key] = (q, old[1] + 1, old[2] or not _equal(old[0], q))

    eligible = 0
    assets = defaultdict(list)
    for key, (q, n, conflict) in latest.items():
        if conflict:
            rejected["conflict"] += n
            continue
        if n > 1:
            rejected["duplicate"] += n - 1
        m = catalog.get(key)
        reason = _reject(m, q, ticket)
        if reason:
            rejected[reason] += 1
            continue
        eligible += 1
        assets[m.asset].append((_key(q), q, m.group))

    ready = defaultdict(list)
    unique = waiting = 0
    for asset, paths in assets.items():
        if len({path[2] for path in paths}) != 1:
            rejected["classification"] += len(paths)
            continue
        unique += 1
        if len(paths) > 1:
            rejected["alias"] += len(paths) - 1
        if asset in last and now - last[asset] < 300:
            rejected["cooldown"] += 1
            continue
        rank, q, group = min(paths)
        ready[group].append((rank, asset, q))
        waiting += 1

    group_order = sorted(ready)
    for group in group_order:
        ready[group].sort(reverse=True)
    offset = turn % (len(group_order) or 1)
    cycle = deque(group_order[offset:] + group_order[:offset])
    used = {v: 0 for v in sorted(providers)}
    shortlist = []
    while cycle and len(shortlist) < capacity:
        group = cycle.popleft()
        queue = ready[group]
        while queue:
            _, asset, q = queue.pop()
            if used[q.venue] >= providers[q.venue].slots:
                rejected["budget"] += 1
                continue
            used[q.venue] += 1
            shortlist.append(dict(venue=q.venue, pair=q.pair, asset=asset, group=group, at=q.at))
            break
        if queue:
            cycle.append(group)
    unvisited = sum(map(len, ready.values()))
    if unvisited:
        rejected["capacity"] += unvisited
    counts = dict(input=len(quotes), fresh=fresh, pairs=len(latest), eligible=eligible,
                  assets=unique, waiting=waiting, selected=len(shortlist))
    if sum(rejected.values()) + len(shortlist) != len(quotes) or sum(used.values()) != len(shortlist):
        raise ArithmeticError("reconciliation error")
    return dict(counts=counts, rejects=dict(sorted(rejected.items())),
                shortlist=shortlist, used=used, research_only=True)
