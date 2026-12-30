"""Count distinct rules with common ZEC identities in the four full panels."""
from collections import defaultdict
from decimal import Decimal, localcontext
from itertools import product


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
PANELS = tuple(product(("kucoin", "binance"), ("0", "200")))
VIEWS = ("endpoints", "entries", "days")


def _panel(cases, feed, micro):
    votes = {view: defaultdict(lambda: (set(), set())) for view in VIEWS}
    for rule in RULES:
        case = rule, "full", feed, micro
        if case not in cases:
            raise ValueError("missing full account")
        # First net signed amounts within this account only, including all
        # ZEC purchases on the same entry day. A rule casts one vote per key.
        amounts = {view: defaultdict(Decimal) for view in VIEWS}
        for sale in cases[case]:
            if sale["symbol"] != "ZEC":
                continue
            entry, exit_time = sale["entry"], sale["exit"]
            if not entry or not exit_time:
                raise ValueError("incomplete purchase identity")
            net = Decimal(sale["credit"]) - Decimal(sale["debit"])
            if not net.is_finite() or net != Decimal(sale["net"]):
                raise ValueError("unverified ZEC settlement")
            amounts["endpoints"][entry + "|" + exit_time] += net
            amounts["entries"][entry] += net
            amounts["days"][entry[:10]] += net
        for view, totals in amounts.items():
            for identity, net in totals.items():
                traded, won = votes[view][identity]
                traded.add(rule)
                if net > 0:
                    won.add(rule)
    return votes


def _summary(panels):
    identities = set().union(*(p.keys() for p in panels))
    common = set.intersection(*(set(p) for p in panels))
    counts = {}
    for key in identities:
        pairs = [p.get(key, (set(), set())) for p in panels]
        counts[key] = tuple(len(set.intersection(*sets)) for sets in zip(*pairs))
    out = dict(union=len(identities), common_identities=len(common),
               with_common_rule=sum(t > 0 for t, _ in counts.values()), histogram={})
    for j, name in enumerate(("traded", "won")):
        bins = {str(n): 0 for n in range(len(RULES) + 1)}
        for count in counts.values():
            bins[str(count[j])] += 1
        peak = max((v[j] for v in counts.values()), default=0)
        out["histogram"][name] = bins
        out[name + "_all"] = bins[str(len(RULES))]
        out["max_" + name] = peak
        out["broadest_" + name] = sorted(k for k, v in counts.items() if v[j] == peak)
    return out


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        panels = {f + "|" + m: _panel(cases, f, m) for f, m in PANELS}
        result = {key: {v: _summary([p[v]]) for v in VIEWS} for key, p in panels.items()}
        result["global"] = {v: _summary([p[v] for p in panels.values()]) for v in VIEWS}
    return result
