"""PIP coverage. Separate a candidate's entry hint from a usable replacement slot."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


FIXED = Path(__file__).resolve().parents[3]
SOURCE = FIXED / 'operator/coverage'


def pin(file, expected):
    blob = file.read_bytes()
    assert sha256(blob).hexdigest() == expected, file
    return blob


def archive():
    plan = json.loads(pin(SOURCE / 'first/Research.json',
        'faa74ec29cf518fe2786141c362416a57a4cde67e45962e6a0f28bd7b03d1208'))
    registered = pin(SOURCE / 'Hypothesis.md', plan['registered'])
    selector = pin(SOURCE / 'allocation.py', plan['chooser'])
    projection = pin(SOURCE / 'headroom.py', plan['universe'])
    discover = pin(FIXED / 'opportunity/discovery/discover.py', plan['sources']['discover'])
    stage = FIXED / 'operator/trial02'
    manifest = json.loads(pin(stage.with_suffix('.json'), plan['scanner']))
    feed = pin(stage / 'data/feeds.py', manifest['data/feeds.py'])
    chart = pin(stage / 'agents/market.py', manifest['agents/market.py'])
    assert b'Protect position one' in registered and b"max(1,c['tier'])" in selector
    assert b'active=f._entry_hint(c,at)' in projection and b'counts[c.pair]==1' in projection
    assert b'full = usable if len(usable) >= 3 else ordered' in discover
    assert b'_active_pool(c, now) and number(c.change_5m, 0, 25)' in feed
    assert b'not number(c.change_5m, 0, 25)' in chart and b'len(bars) < 3' in chart
    observed = json.loads(pin(SOURCE / 'first/Discovery.json',
        '2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5'))
    assert not observed['halt'] and not observed['issues'] and not observed['rejections']
    assert [e['position'] for e in observed['events']] == list(range(1, 13))
    return observed['events']


def verify():
    events = archive()
    old, chosen_old, prior_ready = set(), set(), set()
    active_keys, outside_keys, unseen_keys = set(), set(), set()
    coins, pools, cohort, history = {}, {}, {}, {}
    totals, excluded, counts = Counter(), Counter(), Counter()
    new_by_time, open_by_time = [], []
    for e in events:
        p, rows, ordered, h = e['position'], e['rows'], e['baseline'], e['health']
        assert e['state'] == h['state'] == 'partial' and h['invalid'] == h['expired'] == 0
        assert 3 < len(rows) < h['priced'] and len(ordered) == len(set(ordered)) == 3
        assert all(r['valid'] and type(r['tier']) is int and 0 <= r['tier'] <= 2 for r in rows)
        assert len(rows) == len({r['coin'] for r in rows}) == len({r['pool'] for r in rows})
        assert not any(r['surge'] for r in rows)
        by = {r['coin']: r for r in rows}
        totals.update(lookups=h['leads'] + h['watch_ids'], priced=h['priced'], ranked=len(rows),
                      outside_support=h['priced']-len(rows), shortlisted=len(ordered))
        open_slots = []
        for slot, coin in enumerate(ordered, 1):
            r = by[coin]
            assert r['canonical'] and r['tier'] > 0 and not r['direct']
            if coin not in old:
                excluded['first'] += 1
            elif slot == 1:
                excluded['leader'] += 1
            elif coin in prior_ready or r['ready']:
                excluded['both' if coin in prior_ready and r['ready'] else
                         'prior_only' if coin in prior_ready else 'current_only'] += 1
            else:
                open_slots.append((slot, r))
                excluded['free'] += 1
        candidates, seen_active = [], []
        for r in rows:
            coin, pair = r['coin'], r['pool']
            assert coins.setdefault(coin, pair) == pair and pools.setdefault(pair, coin) == coin
            key = coin, pair
            history.setdefault(key, []).append((p, r['tier'], r['ready'], coin in ordered))
            if p <= 2:
                assert not r['ready']
            active = r['tier'] > 0
            failed = not active and r['canonical'] and r['ready']
            assert not active or r['canonical']
            if active:
                active_keys.add(key)
            totals.update(active=active, inactive=failed, unresolved=not active and not failed,
                          canonical=r['canonical'], ready=r['ready'], direct=r['direct'])
            if coin in ordered:
                continue
            unseen = coin not in old and coin not in chosen_old
            counts.update(omitted=1, active=active, unseen=unseen, inactive=failed,
                          active_ready=active and r['ready'], unseen_ready_active=unseen and active and r['ready'])
            if unseen and failed:
                counts['unseen_ready_inactive'] += 1
                cohort.setdefault(key, p)
            if active:
                outside_keys.add(key)
                if unseen:
                    unseen_keys.add(key)
                (candidates if unseen else seen_active).append(r)
                if unseen and p <= 2:
                    counts['short_history'] += 1
        new_by_time.append(len(candidates))
        open_by_time.append(len(open_slots))
        assert not candidates or not open_slots
        if open_slots:
            assert p == 7 and [(i,r['tier']) for i,r in open_slots] == [(2,2)]
            assert [r['tier'] for r in seen_active] == [1,1]
        prior_ready.update(coin for coin in ordered if by[coin]['ready'])
        old.update(ordered)
        chosen_old.update(e['chosen'])
    assert totals == dict(lookups=781, priced=748, ranked=526, outside_support=222,
                          shortlisted=36, active=73, inactive=49, unresolved=404,
                          canonical=497, ready=98, direct=12)
    assert excluded == dict(first=12, leader=11, both=5, prior_only=4, current_only=3, free=1)
    assert counts == dict(omitted=490, active=37, unseen=419, inactive=49, active_ready=19,
                          unseen_ready_active=0, unseen_ready_inactive=48, short_history=5)
    assert new_by_time == [3,2,2,1]+[0]*8 and open_by_time == [0]*6+[1]+[0]*5
    assert len(coins) == len(pools) == 45
    assert (len(active_keys), len(old), len(outside_keys), len(unseen_keys)) == (13,12,11,5)
    # Descriptive only. Use each pair once and count future observations without imputing missing data.
    lengths, recoveries = [], []
    for key, first in cohort.items():
        future = [row for row in history[key] if row[0] > first]
        lengths.append(len(future))
        recovery = next((row for row in future if row[1] > 0), None)
        if recovery is not None:
            recoveries.append((first, *recovery))
    assert len(cohort) == 11 and (min(lengths), max(lengths)) == (2,9)
    assert recoveries == [(5, 10, 1, True, True)]
    return dict(supply=dict(totals), exclusions=dict(excluded), unselected=dict(counts),
                distinct=dict(active=len(active_keys), selected=len(old), active_outside=len(outside_keys),
                              unseen_active=len(unseen_keys)),
                unseen_active=new_by_time, movable=open_by_time,
                chart_cohort=dict(pairs=len(cohort), first_recoveries=len(recoveries),
                                  min_followup=min(lengths), max_followup=max(lengths)))


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
