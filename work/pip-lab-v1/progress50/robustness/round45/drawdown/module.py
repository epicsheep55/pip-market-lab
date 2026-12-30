"""ZEC entries with divergent exit timestamps across full-history rules."""
from collections import Counter, defaultdict
from decimal import Decimal


def _panel(entries):
    divergent = []
    endpoint_support = Counter()
    mixed_win = mixed_exit_win = mixed_same_exit = split_wins = 0
    largest = 0
    for entry, by_rule in sorted(entries.items()):
        decisions = {r["decision"] for r in by_rule.values()}
        if len(decisions) != 1:
            raise ValueError(("different decisions at one entry", entry))
        exits = defaultdict(list)
        for row in by_rule.values():
            net = Decimal(row["credit"]) - Decimal(row["debit"])
            if not net.is_finite() or net != Decimal(row["net"]) or row["exit"] < entry:
                raise ValueError(("invalid recorded result", entry))
            exits[row["exit"]].append(net > 0)
        variants = len(exits)
        largest = max(largest, variants)
        outcomes = {t: {"rules": len(v), "wins": sum(v)} for t, v in sorted(exits.items())}
        endpoint_support.update(x["wins"] for x in outcomes.values())
        mixed_same_exit += sum(0 < x["wins"] < x["rules"] for x in outcomes.values())
        wins = sum(x["wins"] for x in outcomes.values())
        mixed = 0 < wins < len(by_rule)
        mixed_win += int(mixed)
        if variants > 1:
            mixed_exit_win += int(mixed)
            strongest = max(x["wins"] for x in outcomes.values())
            split_wins += int(wins > strongest)
            divergent.append(dict(decision=next(iter(decisions)), entry=entry,
                                  rules=len(by_rule), wins=wins, exit_variants=variants,
                                  strongest_identical_exit=strongest, exits=outcomes))
    return dict(entries=len(entries), divergent_exits=len(divergent), mixed_win=mixed_win,
                mixed_exit_win=mixed_exit_win, distinct_endpoints=sum(endpoint_support.values()),
                max_exit_variants=largest, divergent=divergent,
                mixed_same_exit_endpoints=mixed_same_exit, split_winning_entries=split_wins,
                max_identical_exit_wins=max(endpoint_support, default=0),
                nine_identical_exit_wins=endpoint_support[9],
                identical_exit_support={str(n): endpoint_support[n] for n in range(10)})


def analyze(cases):
    panels = {}
    for (rule, window, feed, micro), sales in cases.items():
        if window != "full":
            continue
        panel = panels.setdefault((feed, micro), defaultdict(dict))
        for row in sales:
            if row["symbol"] != "ZEC":
                continue
            entry = row["entry"]
            if not entry or not row["decision"] or rule in panel[entry]:
                raise ValueError(("missing or repeated entry", rule, entry))
            panel[entry][rule] = row
    return {"|".join(key): _panel(entries) for key, entries in sorted(panels.items())}
