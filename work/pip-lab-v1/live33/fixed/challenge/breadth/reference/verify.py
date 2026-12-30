"""Closed anonymous discovery audit. Read only the registered rule and the sealed observations."""
from collections import Counter
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[3] / 'operator' / 'coverage'
RULE = 'e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb'
DATA = '2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5'


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    assert sha256((ROOT/'Hypothesis.md').read_bytes()).hexdigest() == RULE
    raw = (ROOT/'first/Discovery.json').read_bytes()
    assert sha256(raw).hexdigest() == DATA
    record = json.loads(raw)
    events = record['events']
    assert len(events) == 12 and record['halt'] is None and not record['issues'] and not record['rejections']
    gaps = [b['start_ns'] - a['start_ns'] for a, b in pairwise(events)]
    assert all(a['finish_ns'] < b['start_ns'] for a, b in pairwise(events))
    assert events[-1]['finish_ns'] - events[0]['start_ns'] < 600_000_000_000
    baseline, branch, protected, active, universe = set(), set(), set(), set(), set()
    overlaps, exclusive, tiers = Counter(), Counter(), Counter()
    trace, swaps, slots, graph, coverage = [], [], [], [], Counter()
    replaced_zero = admitted_zero = 0
    for pos, e in enumerate(events, 1):
        rows, orig, h = e['rows'], e['baseline'], e['health']
        assert type(e['position']) is int and pos == e['position'] == h['position']
        assert e['start_ns'] < e['finish_ns'] and e['state'] == h['state'] == 'partial'
        assert h['slots'] == '1,2,3' and h['ranked'] == h['selected'] == len(set(orig)) == len(orig) == 3
        assert any(h[f'quote_{i+1}'] == 'partial' for i in range(h['quotes']))
        coverage['dex_quotes'] += h['quotes']
        coverage['listing'] += sum(h[k] == 'ok' for k in ('profiles', 'boosts'))
        coverage['gecko_lists'] += sum(h[k] == 'ok' for k in ('trending_pools', 'new_pools'))
        indexed = {r['coin']: r for r in rows}
        assert len(indexed) == len(rows) == len({r['pool'] for r in rows})
        assert all(type(n) is int and n in indexed for n in orig + e['chosen'])
        for r in rows:
            assert all(type(r[k]) is int and r[k] > 0 for k in ('coin', 'pool'))
            assert all(type(r[k]) is bool for k in ('valid', 'canonical', 'direct', 'ready', 'surge'))
            assert r['valid'] and type(r['tier']) is int and 0 <= r['tier'] <= 3
        universe.update(indexed)
        good = [r for r in rows if r['valid'] and r['canonical'] and r['tier'] >= 1]
        active.update(r['coin'] for r in good)
        outside = [r for r in good if r['coin'] not in orig and r['coin'] not in baseline]
        zero = [r for r in rows if r['valid'] and r['canonical'] and r['tier'] == 0
                and r['coin'] not in orig and r['coin'] not in branch]
        now = {n for n in orig if indexed[n]['ready'] or indexed[n]['surge'] or indexed[n]['tier'] == 3}
        assert now == {n for n in orig if indexed[n]['ready']}
        choices, possible = [], set()
        for rank, n in enumerate(orig, 1):
            r = indexed[n]
            tiers[r['tier']] += 1
            flags = dict(first_slot=rank == 1, original_debut=n not in baseline,
                         current=n in now, prior=n in protected)
            reasons = [k for k in flags if flags[k]]
            overlaps.update(reasons)
            exclusive[reasons[0] if reasons else 'open'] += 1
            if reasons:
                continue
            slots.append(dict(position=pos, rank=rank, coin=n, tier=r['tier'], unseen_zero=len(zero),
                              ready_zero=sum(t['ready'] for t in zero), direct_zero=sum(t['direct'] for t in zero)))
            for j, x in enumerate(outside):
                if x['tier'] < r['tier'] or (r['direct'] and not x['direct']):
                    continue
                possible.add(x['coin'])  # original history only
                if x['coin'] not in branch:
                    key = (r['tier'], -rank, -x['tier'], -int(x['ready']), -int(x['direct']), j)
                    choices.append((key, rank, x['coin']))
        graph.append(possible)
        selected = orig.copy()
        if choices:
            _, rank, newcomer = min(choices)
            swaps.append((pos, rank, selected[rank-1], newcomer))
            replaced_zero += indexed[selected[rank-1]]['tier'] == 0
            admitted_zero += indexed[newcomer]['tier'] == 0
            selected[rank-1] = newcomer
        assert selected == e['chosen'] and type(e['edges']) is int and e['edges'] == len(choices)
        protected.update(now)
        baseline.update(orig)
        branch.update(selected)
        assert baseline <= branch
        trace.append(dict(position=pos, chosen=selected, eligible=len(good), edges=len(choices),
                          fresh_active=[r['coin'] for r in outside], tier38=indexed[38]['tier']))

    # Enumerate all sets obtainable by taking at most one eligible outsider per screen.
    reachable = {frozenset()}
    for options in graph:
        reachable |= {s | {n} for s in reachable for n in options - baseline if n not in s}
    upper = max(map(len, reachable))
    added = branch - baseline
    earlier = sum(n in baseline for _, _, _, n in swaps)
    assert len(swaps) == len(added) + earlier and len(added) <= upper
    assert dict(coverage) == record['activity'] and coverage.total() == sum(e['health']['reads'] for e in events)
    assert {k+'_200': v for k, v in coverage.items()} == record['http']
    assert len(baseline) == len(branch) == 12 and not swaps and upper == 0 and active - baseline == {38}
    assert len(slots) == 1 and exclusive == dict(first_slot=12, original_debut=11, current=8, prior=4, open=1)
    partial = sum(e['state'] == 'partial' for e in events)
    return dict(positions=len(trace), partial=partial, complete=len(trace)-partial, slots=sum(tiers.values()),
                rows=sum(len(e['rows']) for e in events), coins=len(universe), active_coins=sorted(active),
                eligible=sum(t['eligible'] for t in trace), baseline=sorted(baseline), overlay=sorted(branch),
                overlap=dict(overlaps), exclusive=dict(exclusive), baseline_tiers=[tiers[i] for i in range(4)],
                replaceable=slots, edges=sum(t['edges'] for t in trace), replacements=len(swaps),
                replaced_zero=replaced_zero, admitted_zero=admitted_zero, earlier=earlier, additional=len(added),
                upper=upper, lost=len(baseline - branch), reads=dict(coverage),
                gap_ns=[min(gaps), max(gaps)], screens=trace)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
