"""Verify the closed anonymous study offline. No collector imports or replay."""
from collections import Counter
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
import json

STUDY = Path(__file__).resolve().parents[3] / 'operator' / 'study'
SEALS = 'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'
CODE = '4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897'


def verify():
    if not __debug__:
        raise RuntimeError('Use Python without optimization')

    def read(file, digest):
        data = file.read_bytes()
        assert sha256(data).hexdigest() == digest, file.name
        return data

    seals = json.loads(read(STUDY / 'Seals.json', SEALS))
    archive = {k: json.loads(read(STUDY / 'one' / k, v)) for k, v in seals.items()}
    obs, detail, plan = (archive[x + '.json'] for x in ('Observations', 'Detail', 'Research'))
    assert plan['code'] == CODE and len(seals) == 6
    read(STUDY / 'release.py', CODE)
    cycles = obs['cycles']
    schedule = ''.join(plan['scheduled'])
    assert schedule == 'ABBABAABABBA' and len(cycles) == len(detail['screens']) == 12
    assert detail['halt'] is None and not detail['problems'] and detail['authorization'] is False
    prior = 'Research.json'
    for i in range(3):
        name = f'Round{i + 1}.json'
        rnd = archive[name]
        assert rnd['previous'] == seals[prior] and rnd['halt'] is None
        assert rnd['cycles'] == cycles[i*4:i*4+4]
        assert rnd['requests'] == [q for q in detail['requests'] if i*4 < q['position'] <= i*4+4]
        prior = name
    assert seals[prior] == detail['terminal']
    starts = [c['screen_us'] for c in cycles]
    gaps = [b-a for a, b in pairwise(starts)]
    assert obs['start_us'] == plan['start_us'] <= starts[0]
    assert obs['until_us'] == plan['until_us'] > cycles[-1]['review_us']
    assert all(c['screen_us'] < c['review_us'] < end for c, end in zip(cycles, starts[1:]+[obs['until_us']]))
    assert len(detail['diagnostics']) == len(detail['details']) == 36
    seen, counts, orders, first, attempts, requests = Counter(), Counter(), [], [], [], []
    refresh, full_repeats, coverage = [], [], []
    by_slot = {(q['position'], q['slot']): q for q in detail['requests']}
    for p, (c, screen, arm) in enumerate(zip(cycles, detail['screens'], schedule, strict=True), 1):
        h = screen['health']
        assert p == c['position'] == screen['position'] == h['position']
        assert h['slots'] == '1,2,3' and h['ranked'] == h['selected'] == 3 and h['state'] == 'partial'
        assert h['profiles'] == h['boosts'] == 'ok'
        coverage.append([h['leads'], h['priced']])
        assert h['trending_pools'] == ('ok' if p == 1 else 'cached' if p < 10 else 'deferred')
        assert h['new_pools'] == ('ok' if p in (4, 7, 10) else 'deferred')
        if 'ok' in (h['trending_pools'], h['new_pools']):
            refresh.append(p)
        order = [row['coin'] for row in c['rows']]
        assert len(set(order)) == len(order) == 3
        if all(seen[n] for n in order):
            full_repeats.append(p)
        orders.append(order)
        for s, row in enumerate(c['rows'], 1):
            idx, n = 3*(p-1)+s-1, row['coin']
            diag, log = detail['diagnostics'][idx], detail['details'][idx]
            assert p == diag['position'] == log['position'] and s == row['slot'] == diag['slot'] == log['slot']
            assert row['selected'] is True and row['started'] is False and row['pool'] == n
            reason, attempt = diag['reason'], row['attempt']
            assert (reason == 'repeat') == bool(seen[n])
            if not seen[n]:
                first.append([p, s, n, reason])
            seen[n] += 1
            counts[arm + '_' + reason] += 1
            assert row['preflight'] is {'repeat': None, 'safety_refused': False, 'assigned': True}[reason]
            assert log['dispatches'] == int(reason == 'assigned') and log['measures'] is None
            if reason != 'assigned':
                assert attempt is None
                continue
            assert (attempt['method'], attempt['bps']) == {'A': ('order', 74), 'B': ('build', 75)}[arm]
            assert attempt['event'] == 'entry_refused' and attempt['amount'] == row['amount']
            assert row['amount'] * 4 == diag['target_8'] * 5
            req = by_slot[p, s]
            assert log['begin_ns'] <= req['ns'] <= log['finish_ns'] < log['review_ns']
            assert c['screen_us'] <= by_slot[p, 0]['us'] <= req['us'] < c['review_us']
            if not attempts or attempts[-1][0] != p:
                requests.append((p, 0, 'price'))
            requests.append((p, s, 'entry'))
            attempts.append([p, s, n, arm, row['amount'], diag['target_8'], attempt['reason']])
    assert requests == [(q['position'], q['slot'], q['kind']) for q in detail['requests']]
    assert sorted({a[0] for a in attempts}) == refresh == [1, 4, 7, 10]
    assert detail['counts']['gecko_lists'] == detail['counts']['price'] == len(refresh)
    assert len(first) == 8 and len(attempts) == detail['counts']['entry'] == 5
    rounds = [Counter(a[3] for a in attempts if (a[0]-1)//4 == i) for i in range(3)]
    assert rounds == [{'A': 3}, {'A': 1}, {'B': 1}]
    return dict(schedule=schedule, orders=orders, first=first, fully_repeated=full_repeats,
                frequency=dict(seen), counts=dict(counts), attempts=attempts, gecko_ok=refresh,
                rounds=list(map(dict, rounds)), leads_priced=coverage,
                distinct_orders=len(set(map(tuple, orders))), distinct_sets=len(set(map(frozenset, orders))),
                order_changes=sum(x != y for x, y in pairwise(orders)),
                set_changes=sum(set(x) != set(y) for x, y in pairwise(orders)),
                gaps_us=[min(gaps), max(gaps)], span_us=starts[-1]-starts[0])


if __name__ == '__main__':
    print(json.dumps(verify()))
