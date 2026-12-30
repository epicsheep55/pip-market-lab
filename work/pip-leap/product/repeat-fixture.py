"""Offline synthetic repeat-rule audit. No external inputs or writes."""

from collections import Counter
from fractions import Fraction as F
from itertools import combinations, product
import json
import random

# Three illustrated categories, then six verified empty categories.
# Dot means checked-empty, X means invalid. A colon marks USDC.
# Numbers are gross returns in percent. Only starts 9 to 18 are scored.
EXAMPLE = {
    7: "A:0 B0 .", 8: "A0 B0 .", 9: "A-1 B0 C1", 10: "A? B1 .",
    11: "A0 . .", 12: ". . .", 13: "B0 C0 .", 14: "C0 B0 .",
    15: "X", 16: "A0 B0 .", 17: "A0 B0 .", 18: "A1 D-2 E0.5",
}


def average(values):
    group = tuple(values)
    return sum(group, F(0)) / len(group) if group else None


def decode(text):
    if text is None or text == "X":
        return None
    cells = text.split()
    if len(cells) != 3:
        return None
    leaders = {}
    seen = set()
    for team, word in enumerate(cells + ["."] * 6):
        if word == ".":
            continue
        base = word[0]
        if base not in "ABCDE" or base in seen:
            return None
        seen.add(base)
        quote = "USDC" if word[1:2] == ":" else "USDT"
        rate = word[2:] if quote == "USDC" else word[1:]
        try:
            leaders[team] = (base, quote, None if rate == "?" else F(rate))
        except (ValueError, ZeroDivisionError):
            return None
    return leaders


def classify(inputs):
    leaders = {i: decode(inputs.get(i)) for i in range(7, 19)}
    status, rows = {}, {}
    for i in range(9, 19):
        if any(leaders[j] is None for j in (i-2, i-1, i)):
            status[i] = "invalid history or decision"
            continue
        if not leaders[i]:
            status[i] = "valid empty"
            continue
        batch = []
        for team, (base, quote, gross) in leaders[i].items():
            previous = [leaders[j][team] for j in (i-1, i-2)
                        if team in leaders[j] and leaders[j][team][0] == base]
            batch.append(dict(team=team, base=base, quote=quote, gross=gross,
                              repeat=bool(previous),
                              switch=any(p[1] != quote for p in previous)))
        rows[i] = batch
        status[i] = "missing bid" if any(p["gross"] is None for p in batch) else "paired"
    return status, rows


def score(inputs, allowance=F(2, 1000)):
    status, rows = classify(inputs)
    stats, bases = {}, Counter()
    avoided, missed = F(0), F(0)
    for i, batch in rows.items():
        if status[i] != "paired":
            continue
        k = len(batch)
        returns = [(100 + p["gross"]) * (1 - allowance) - 100 for p in batch]
        skipped = tuple(j for j, p in enumerate(batch) if p["repeat"])
        active = [v for j, v in enumerate(returns) if j not in skipped]
        old = average(returns)
        new = sum(active, F(0)) / k
        expected = -old * len(skipped) / k
        for j in skipped:
            value = -returns[j] / k
            bases[batch[j]["base"]] += value
            avoided += max(F(0), value)
            missed += max(F(0), -value)
        mixed = (average(active) - average(returns[j] for j in skipped)
                 if active and skipped else None)
        stats[i] = dict(K=k, returns=returns, skipped=skipped,
                        original=old, skip=new, change=new-old,
                        random=old+expected, advantage=new-old-expected, mixed=mixed)
    keys = ("original", "skip", "change", "random", "advantage", "mixed")
    result = {k: average(row[k] for row in stats.values() if row[k] is not None)
              for k in keys}
    count = len(stats)
    if count:
        result["avoided"] = avoided / count
        result["missed"] = missed / count
        result["without_best"] = ((result["change"] * count -
                                  max(s["change"] for s in stats.values())) / (count-1)
                                  if count > 1 else None)
        result["without_base"] = {base: result["change"] - amount / count
                                  for base, amount in bases.items()}
    return status, rows, stats, result


def random_control(stats, draws=10000, seed=17281):
    # Only enumerate this tiny invented fixture, never a large real history.
    if not stats:
        return None
    groups = []
    for s in stats.values():
        k, m, net = s["K"], len(s["skipped"]), s["returns"]
        options = {chosen: -sum((net[j] for j in chosen), F(0))/k
                   for chosen in combinations(range(k), m)}
        groups.append((k, m, options))
    schedules = [average(sc) for sc in product(*(g[2].values() for g in groups))]
    observed = average(s["change"] for s in stats.values())
    exact_hits = sum(delta >= observed for delta in schedules)
    exact_ties = schedules.count(observed)
    rng = random.Random(seed)
    hits = ties = 0
    tolerance = F(1, 10**12)
    # One call per start per draw, including when all or none are skipped.
    # Map ordered category positions to an unordered subset of fixed size.
    for _ in range(draws):
        effect = average(mapping[tuple(sorted(rng.sample(range(k), m)))]
                         for k, m, mapping in groups)
        tied = abs(effect-observed) <= tolerance
        ties += int(tied)
        hits += int(effect > observed or tied)
    return dict(exact_count=len(schedules), exact_hits=exact_hits,
                exact_ties=exact_ties, exact_mean_change=average(schedules),
                draws=draws, seed=seed, hits=hits, ties=ties)


def display(obj):
    if isinstance(obj, F):
        return float(obj)
    raise TypeError(type(obj).__name__)


def audit():
    status, rows, stats, net = score(EXAMPLE)
    gross = score(EXAMPLE, F(0))[3]
    control = random_control(stats)
    assert tuple(stats) == (9, 11, 13, 14, 18)
    assert status[12] == "valid empty" and status[10] == "missing bid"
    assert all(status[i] == "invalid history or decision" for i in (15, 16, 17))
    assert sum(map(len, rows.values())) == 13
    assert sum(p["gross"] is not None for batch in rows.values() for p in batch) == 12
    assert sum(s["K"] for s in stats.values()) == 11
    assert sum(len(s["skipped"]) for s in stats.values()) == 4
    assert stats[14]["skipped"] == () and stats[11]["skip"] == 0
    assert rows[9][0]["switch"] and sum(p["switch"] for b in rows.values() for p in b) == 1
    assert gross["change"] == 0 and gross["original"] == F(-1, 30)
    assert net["change"] == F(8, 100)
    assert net["missed"] == F("0.0532") and net["avoided"] == F("0.1332")
    assert net["without_best"] == F("-0.0165")
    assert net["without_base"] == {"A": F(1, 75), "B": F(1, 15)}
    assert net["mixed"] == F("-0.12475")
    assert net["advantage"] == F(-499, 45000)
    assert (control["exact_count"], control["exact_hits"], control["exact_ties"]) == (9, 5, 1)
    assert control["exact_mean_change"] == net["random"] - net["original"]
    assert score({**EXAMPLE, 10: "A0 B1 ."})[3]["change"] == F(101, 6000)
    assert score({**EXAMPLE, 9: "A-1 B? C1"})[3]["change"] == F("-0.0165")
    assert tuple(score({**EXAMPLE, 10: "X"})[2]) == (9, 13, 14, 18)
    assert decode("A0 A:0 .") is None
    blank = {k: ". . ." for k in EXAMPLE}
    assert score(blank)[3]["change"] is None and random_control({}) is None
    return dict(synthetic_only=True, status=status, starts=stats,
                net=net, before_costs=gross, random_control=control)


if __name__ == "__main__":
    print(json.dumps(audit(), default=display, indent=2))
