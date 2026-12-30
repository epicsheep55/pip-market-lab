"""Descriptive attribution only. Reuse archived fills, never originate an order."""
from __future__ import annotations
from collections import Counter
import json
import random

import debate as d


def group(fills):
    values = [x["net"] for x in fills]
    return dict(n=len(values), wins=sum(x > 0 for x in values), net=sum(values),
                mean=sum(values) / len(values) if values else None)


def day_pnl(trades, lo, hi):
    days = [0.] * ((hi - lo) // 86400)
    for x in trades:
        days[(x["sell"] - lo - 1) // 86400] += x["net"]
    return days


def interval(days):
    """Circular seven-day bootstrap of daily closed P&L, seed 19, 10,000 replicates."""
    rng = random.Random(19)
    n = len(days)
    blocks, tail = divmod(n, 7)
    twice = days * 2
    full = [sum(twice[i:i+7]) for i in range(n)]
    partial = [sum(twice[i:i+tail]) for i in range(n)]
    sample = sorted(sum(rng.choice(full) for _ in range(blocks)) + rng.choice(partial)
                    for _ in range(10_000))
    return [sample[250], sample[9749]]


def audit(key):
    log = json.loads((d.HERE / f"ledger-{key}.json").read_bytes())
    lo, hi = log["from_inclusive"], log["to_exclusive"]
    yes = set(log["judge"]["signals"])
    proposer = log["proponent"]["cases"]["primary"]["trades"]
    judge = log["judge"]["cases"]["primary"]["trades"]
    bought = {x["signal"] for x in proposer}
    again = {x["signal"] for x in judge}
    same = bought & again
    keep = group(x for x in proposer if x["signal"] in yes)
    veto = group(x for x in proposer if x["signal"] not in yes)
    old_only = group(x for x in proposer if x["signal"] not in same)
    new_only = group(x for x in judge if x["signal"] not in same)
    shared_change = (group(x for x in judge if x["signal"] in same)["net"]
                     - group(x for x in proposer if x["signal"] in same)["net"])
    delta = group(judge)["net"] - group(proposer)["net"]
    if abs(new_only["net"] - old_only["net"] + shared_change - delta) > 1e-10:
        raise ValueError("path attribution does not reconcile")
    if abs(keep["net"] + veto["net"] - group(proposer)["net"]) > 1e-10:
        raise ValueError("proposal attribution does not reconcile")
    pn = day_pnl(proposer, lo, hi)
    jn = day_pnl(judge, lo, hi)
    return dict(proposals=len(log["debate"]), accepted=len(yes),
                vetoes_overlapping=Counter(v for r in log["debate"] for v in r["judge"]["vetoes"]),
                control_fills_accepted=keep, control_fills_vetoed=veto,
                proponent_only=old_only, judge_only=new_only, shared_count=len(same),
                shared_net_change=shared_change, judge_minus_proponent=delta,
                bootstrap_95_usd=dict(judge=interval(jn), proponent=interval(pn),
                    paired_difference=interval([a-b for a,b in zip(jn,pn)])))


if __name__ == "__main__":
    result = {key: audit(key) for key in d.PERIODS}
    d.save("matched.json", result)
    print(d.packed(result["ab"]).decode("utf-8"))
