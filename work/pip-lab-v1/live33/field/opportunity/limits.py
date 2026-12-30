"""PIP-466. Identification limits from anonymous public summaries only."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[1]/'operator'
PIN = {
    'Memory.json': '95c4678fcb4af847b5260bc0bef75b761a8a0db51c3746fe9e2c7d45c58f1574',
    'BaselineScans.json': '43823076391cdcb40f97da601a71d77bac54703400852c75d3be89cc7cfed0b9',
    'First.json': 'ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517',
    'screens/17738.json': '060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d',
}


def read(name):
    raw = (PUBLIC/name).read_bytes()
    digest = sha256(raw).hexdigest()
    if name in PIN:
        assert digest == PIN[name], name
    return json.loads(raw), digest


def count(n):
    assert type(n) is int and n >= 0
    return n


def utc(stamp):
    return datetime.fromtimestamp(stamp,timezone.utc).isoformat(timespec='seconds')


def history():
    m,_ = read('Memory.json')
    assert all(m[k] is True for k in ('input_matches','write_claim_verified',
                'new_writes_claim_matches','count_claim_matches'))
    c, writes, flags = m['counts'], m['corrected'], m['repeat_overlap']
    assert m['backwards'] == 0 and not any(m['same_timestamp'].values())
    assert sum(flags.values()) == c['timeout_vetoed'] == c['timeout']
    old, new = (writes[k+'_new_repeat'] for k in ('old','new'))
    assert old == flags['both'] + flags['old_only']
    assert new == flags['both'] + flags['new_only'] == m['staged_repeats']['explicit_adverse']
    assert (old, new, flags['old_only'], flags['new_only']) == (227,5,222,0)
    a,b = (writes[k+'_new_hint'] for k in ('old','new'))
    assert (a,b) == (282,8)
    # Every repeat is a hint. Five common repeat writes force at least
    # five common hint writes. The other three new writes can coincide
    # with any of the 277 remaining old hints or 25 other observations.
    overlap = range(max(flags['both'], a+b-c['timeout']), min(a,b)+1)
    assert list(overlap) == [5,6,7,8] and c['timeout']-a >= b-flags['both']
    assert all(val == c[key] for key,val in writes.items())
    return dict(reviews=c['reference_reviews'], timeout_rows=c['timeout'],
                reports=c['reports'], skips=c['skips'], pairs=c['pairs'],
                check_count=None, corrected=writes, repeat_intersection=flags,
                staged_explicit_adverse=new, net_fewer_repeat_writes=old-new,
                net_fewer_hint_writes=a-b, old_only_hint_bounds=[a-max(overlap),a-min(overlap)],
                new_only_hint_bounds=[b-max(overlap),b-min(overlap)],
                independent_cycles=None, attributable_inspections=None)


def baseline():
    before = read('BaselineScans.json')[0]['before']
    assert [s['cycle'] for s in before] == [17664,17683]
    first = read('First.json')[0]
    assert first['cycle'] == 17738 and first['published'] <= first['at']
    assert all(s['candidates']==s['requested']+s['skipped'] for s in before)
    assert before[1]['vetoed'] == before[1]['candidates'] and before[1]['pairs'] == 1
    return dict(cycle_numbers=[x['cycle'] for x in before]+[first['cycle']],
                utc=[utc(x['at']) for x in before]+[utc(first['published'])],
                earlier_recovery_precedes_first_by=first['cycle']-before[1]['cycle'],
                pre_release_pairs_caused_by_release=0,
                confirmed_historical_population_overlap=None)


def row(cycle,item):
    if item is None:
        return None
    assert count(item['cycle']) == cycle
    c = item['counts']
    n, checked, pairs = map(count, (c['candidates'],c['requested'],c['complete']))
    assert n <= 3 and count(item['skipped']) + checked == n
    assert count(item['failed']) + pairs == checked
    if c['reports'] is None:
        assert c['omissions'] is None
    else:
        assert count(c['reports']) + count(c['omissions']) == n
    records = item['row_counts']
    ref = count(records.get('reference',0))
    assert ref <= n and count(records.get('matched',0)) == n
    assert item['projected'] is True and c['holds'] == 0
    return dict(candidates=n,reports=c['reports'],checked=checked,pairs=pairs,reference=ref)


def attributable(n):
    if n is None:
        return None
    return dict(observed=n, possible_newly_selected=[0,n],
                possible_share_percent=[0,100] if n else None)


def summary(rows):
    known = [x for x in rows if x is not None]
    assert known
    def total(k):
        if any(x[k] is None for x in known):
            return None
        return sum(x[k] for x in known)
    margins = {k:attributable(total(k)) for k in ('candidates','reports','checked','pairs')}
    return dict(cycles_expected=len(rows), cycles_observed=len(known),
                gaps=[i+1 for i,x in enumerate(rows) if x is None],
                reference_rows=total('reference'), observed_row_bounds=margins,
                independent_cycles=None, total_inspection_handoffs=None,
                historical_slot_counterfactual=None, causal_rate_change=None)


def build(*, final=False):
    f,_ = read('First.json')
    first = f['cycle']
    rows, digests = [], []
    for i in range(12 if final else 1):
        cycle = first+i
        name = f'screens/{cycle}.json'
        if i and not (PUBLIC/name).is_file():
            rows.append(None)
            digests.append(None)
            continue
        screen,digest = read(name)
        if not i:
            assert screen['at']==f['published'] and screen['cycle']==f['cycle']
            for k in ('candidates','reports','omissions','requested','complete'):
                assert screen['counts'][k]==f['counts'][k]
            assert (screen['skipped'],screen['failed']) == (f['skipped'],f['failed'])
            assert f['approved']==0 and f['vetoed']==3
        rows.append(row(cycle,screen))
        digests.append(digest)
    return dict(historical=history(), timing=baseline(), period=summary(rows),
                screen_sha256=digests, first_counted_once=True, causal_inference=False)


def serialized(*, final=False):
    return json.dumps(build(final=final),indent=2,allow_nan=False)+'\n'
