"""Measure consecutive quote stability. This diagnostic does not vote.

Matching pool and ticket do not prove the intermediary venue was identical.
Keep the implied precision of the reference spot when interpreting movements
near a threshold. A fixed threshold here is exploratory and uncalibrated.
"""
from collections import Counter
import json
from pathlib import Path

from cost_replay import load


def pairs():
    rows = load()
    timings = json.loads(Path(__file__).with_name("quote-timing.json").read_text(encoding="utf8"))
    latest = {}
    for i, row in enumerate(rows):
        prev = latest.get(row.pool)
        # A failure, intervening size, or missing quote breaks continuity.
        latest[row.pool] = i
        if not row.quoted or prev is None or not rows[prev].quoted:
            continue
        prior = rows[prev]
        if ((prior.bridge, prior.extension, prior.entry) !=
                (row.bridge, row.extension, row.entry)):
            continue
        pa, pb, pt = timings[str(prev)]
        a, b, t = timings[str(i)]
        if not (0 <= pb-pa <= 12 and 0 <= b-a <= 12 and prior.observed < row.observed
                and pb < a and 15 <= a-pa <= 75 and prior.time < row.time
                and 0 <= a-row.observed <= 90 and 0 <= pa-prior.observed <= 90):
            continue
        # Same pool and token units. The scaling due to decimals cancels.
        spot_gap = abs(t * row.price / (pt * prior.price) - 1)
        return_drift = abs(row.back / prior.back - 1)
        yield row, prior, spot_gap, return_drift


def stable(pair, bps=75):
    row, prior, gap, drift = pair
    return row.clear and prior.clear and max(gap, drift) * 10_000 <= bps


def stats():
    ps = list(pairs())
    print("Adjacent same market and ticket", len(ps))
    print("Both risk approvals by review", Counter((r.clear, p.clear) for r,p,_,_ in ps))
    for r,p,g,d in ps:
        if r.clear and p.clear:
            print(r.cycle, r.score, p.score, r.plan, "gap bps", round(g*1e4,2),
                  "return drift bps", round(d*1e4,2), "impact %", p.impact, r.impact)
    for threshold in (25, 50, 75, 100):
        group = [x for x in ps if stable(x, threshold)]
        print("At most", threshold, "bps", len(group), Counter(p[0].plan for p in group))


if __name__ == "__main__":
    stats()
