"""Undirected links reconstructed from purchase times, independent of nomination labels."""
from collections import defaultdict


def _components(rows):
    feeds = {"binance": [], "kucoin": []}
    decisions = defaultdict(dict)
    for r in rows:
        f = r.get("feed") or r["signal"]
        d = r["decision"]
        if f not in feeds or f in decisions[d] or not r["symbol"]:
            raise ValueError(("invalid purchase identity", f, d))
        if not d < r["entry"] <= r["exit"]:
            raise ValueError(("invalid interval", f, d))
        decisions[d][f] = r
        feeds[f].append(r)
    for series in feeds.values():
        series.sort(key=lambda r: r["decision"])
        if any(a["exit"] >= b["decision"] for a, b in zip(series, series[1:])):
            raise ValueError("overlapping positions on one feed")

    # A decision is one node even when two different coins were purchased.
    unshared, unequal = set(), set()
    for d, pair in decisions.items():
        shared = len(pair) == 2 and len({(r["symbol"], r["entry"]) for r in pair.values()}) == 1
        if not shared:
            unshared.add(d)
        elif len({r["exit"] for r in pair.values()}) > 1:
            unequal.add(d)

    links = defaultdict(set)
    for d in unshared:
        for f in decisions[d]:
            other = "binance" if f == "kucoin" else "kucoin"
            for prior in feeds[other]:
                p = prior["decision"]
                if p < d and prior["entry"] <= d <= prior["exit"] and (p in unshared or p in unequal):
                    links[d].add(p)
                    links[p].add(d)

    components, visited = [], set()
    for d in sorted(unshared):
        if d in visited:
            continue
        pending, nodes = [d], set()
        while pending:
            node = pending.pop()
            if node not in nodes:
                nodes.add(node)
                pending.extend(links[node] - nodes)
        visited.update(nodes)
        members = [{"feed": f, "decision": t}
                   for t in sorted(nodes & unshared) for f in sorted(decisions[t])]
        components.append(dict(root=min(nodes), size=len(members), members=members))
    components.sort(key=lambda c: c["root"])
    return dict(components=components, n_components=len(components),
                largest=max((c["size"] for c in components), default=0),
                all_connected=len(components) == 1)


def analyze(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["micro"]].append(r)
    return {m: _components(group) for m, group in sorted(groups.items())}
