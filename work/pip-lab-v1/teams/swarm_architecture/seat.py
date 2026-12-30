"""A rolling research seat chosen within the original same-venue ranking.

The initial validation follows screen.py exactly, with an order-preserving
integer sort prefix before the original exact spread fraction.
"""
from collections import Counter, defaultdict, deque
from screen import (Budget, Market, Quote, MAX_ROWS, MAX_TIME, MAX_SLOTS,
                    _name, _int, _valid_budget, _equal, _reject, _key)


def _choose(ordered, providers, capacity, turn, skip):
    # Re-evaluate which groups have any remaining candidates. The second
    # stage still uses exactly the original ranking of available listings.
    queues={}
    for group, items in ordered.items():
        stream=iter(item for item in items if item[1] not in skip)
        first=next(stream,None)
        if first is not None:
            queues[group]=(stream,first)
    names=sorted(queues)
    offset=turn%(len(names) or 1)
    cycle=deque(names[offset:]+names[:offset])
    out=[]
    used={v:0 for v in sorted(providers)}
    budget=0
    while cycle and len(out)<capacity:
        group=cycle.popleft()
        stream,current=queues[group]
        while current is not None:
            _,asset,q=current
            if used[q.venue]>=providers[q.venue].slots:
                budget+=1
                current=next(stream,None)
                continue
            out.append(dict(venue=q.venue,pair=q.pair,asset=asset,group=group,at=q.at))
            used[q.venue]+=1
            following=next(stream,None)
            if following is not None:
                queues[group]=(stream,following)
                cycle.append(group)
            break
    return out,used,budget


def reserve(quotes, catalog, providers, now, ticket=620000, capacity=12, last=None, turn=0):
    """Return (first-pass counts and final shortlist, replacement status).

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
        exact = _key(q)
        prefix = (q.ask-q.bid)*10**12 // (q.ask+q.bid)
        assets[m.asset].append(((prefix,)+exact, q, m.group))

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

    for items in ready.values():
        items.sort()
    selected,used,budget=_choose(ready,providers,capacity,turn,frozenset())
    if budget:
        rejected["budget"]+=budget
    remainder=waiting-len(selected)-budget
    if remainder:
        rejected["capacity"]+=remainder
    if remainder<0 or sum(rejected.values())+len(selected)!=len(quotes) or sum(used.values())!=len(selected):
        raise ArithmeticError("reconciliation error")
    counts=dict(input=len(quotes),fresh=fresh,pairs=len(latest),eligible=eligible,
                assets=unique,waiting=waiting,selected=len(selected))
    result=dict(counts=counts,rejects=dict(sorted(rejected.items())),
                shortlist=selected,used=used,research_only=True)
    if not selected:
        return result,"empty"
    pos=next((i for i in range(1,len(selected)) if selected[i]["group"]==selected[0]["group"]),None)
    if pos is None:
        pos=0
    incumbent=selected[pos]
    if incumbent["asset"] not in last:
        return result,"fresh"
    skip=set(last)
    skip.update(row["asset"] for row in selected)
    if len(skip)>MAX_ROWS:
        return result,"limit"
    group=incumbent["group"]
    for _,asset,q in ready[group]:
        if asset not in skip and q.venue==incumbent["venue"]:
            selected[pos]=dict(venue=q.venue,pair=q.pair,asset=asset,group=group,at=q.at)
            return result,"replaced"
    return result,"unavailable"
