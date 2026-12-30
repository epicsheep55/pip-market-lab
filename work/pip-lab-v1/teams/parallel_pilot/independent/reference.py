"""Reconstruct the historical request order by pairwise comparison of retained ranks."""
import json
import sys
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_check import PILOT, check, inspect


def reconstruct(rows):
    # Source ranks are one-based and identify exactly one retained mint here.
    lanes = ('liquidity', 'activity', 'turnover')
    tvl = {i: Fraction(row['tvl']) for i, row in enumerate(rows, 1)}
    volume = {i: Fraction(row['volume_24h']) for i, row in enumerate(rows, 1)}

    def ahead(lane, a, b):
        if lane == 'turnover':
            left, right = volume[a] * tvl[b], volume[b] * tvl[a]
            if left != right:
                return left > right
        metrics = (tvl, volume) if lane == 'liquidity' else (volume, tvl)
        for metric in metrics:
            if metric[a] != metric[b]:
                return metric[a] > metric[b]
        return rows[a - 1]['pool'] < rows[b - 1]['pool']

    rankings = {}
    for lane in lanes:
        wins = {a: sum(ahead(lane, a, b) for b in tvl if a != b) for a in tvl}
        check(set(wins.values()) == set(range(len(rows))), 'incomplete pairwise ordering')
        rankings[lane] = sorted(wins, key=wins.get, reverse=True)

    occupied = set()
    usage = Counter()
    requests = []
    for lane in lanes * 2:
        for slot, rank in enumerate(rankings[lane], 1):
            row = rows[rank - 1]
            if row['mint'] in occupied or usage[row['quote']] >= 4:
                continue
            occupied.add(row['mint'])
            usage[row['quote']] += 1
            requests.append(dict(lane=lane, source_rank=rank, lane_rank=slot,
                                 quote=row['quote'], ambiguous_symbol=row['ambiguous_symbol']))
            break
    check(len(occupied) == len(requests) <= 6 and max(usage.values()) <= 4, 'capacity')
    return dict(lanes_by_source_rank=rankings, requests=requests, denomination_use=dict(usage))


def expected():
    plan = (PILOT / 'Plan.md').read_bytes()
    rows, scope = inspect()
    return dict(method_sha256=sha256(plan).hexdigest(), evidence=scope, **reconstruct(rows))


if __name__ == '__main__':
    print(json.dumps(expected(), sort_keys=True, indent=2))
