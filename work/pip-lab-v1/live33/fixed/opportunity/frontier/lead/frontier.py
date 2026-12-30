"""First reported quote stop, then votes. Only sealed scanner summaries and source text."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[4]
OP = LAB / 'operator'
EARLIER = LAB.parent / 'progress50/steps/amounts'


def pinned(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, path
    return data.decode('utf-8-sig')


def source_check(receipt):
    # Historical version for these 12 screens. Do not import the observer or the application.
    installed = json.loads(pinned(OP / 'installed.json',
        'be10f8727ba692b7e2cc0cd337808e49437b19e39f19127da7fdbd4020b8e6c0'))
    assert installed['before_cycle'] == receipt['before'] == 17737 and installed['disarmed']
    manifest = json.loads(pinned(OP / 'trial02.json', installed['manifest']))
    names = ('data/feeds.py', 'data/migration.py', 'data/entry_quotes.py', 'core/pipeline.py',
             'agents/market.py', 'agents/proof.py', 'agents/risk.py', 'agents/trade.py',
             'core/models.py')
    source = {name: pinned(OP / 'trial02' / name, manifest[name]) for name in names}
    schema = receipt['source_schema']
    observer = pinned(OP / 'observe.py', schema['observer'])
    classifier = pinned(LAB / 'route_class/classify.py', schema['classifier'])
    assert 'int(rpt[2])==n' in observer and 'labels[classify(r.get("quote_status"))]' in observer
    assert 'c.audit_at is not None' in source['data/feeds.py']
    assert 'f"{len(ready)}/{len(chosen)} reports"' in source['data/feeds.py']
    assert '"unsupported route split": "split_refused"' in classifier
    assert 'raise Unavailable("unsupported route split")' in source['data/entry_quotes.py']
    pipeline = source['core/pipeline.py']
    steps = ['async def _routes(', 'if rug_issues(token, time.time()) or token.migration_verified is False',
             'elif not recent_sale(', 'elif book.get("halt_until")', 'elif chart_blocks_entry(',
             'elif defer:', 'plan = make_plan(', 'return await check()',
             'routed = await asyncio.gather(', 'decision, plan = await self.engine.evaluate(']
    pos = -1
    for step in steps:
        pos = pipeline.index(step, pos + 1)


def overlap(n, *counts):
    # Within one cycle the most disjoint complements minimize the intersection.
    assert all(type(x) is int and 0 <= x <= n for x in counts)
    return [max(0, n - sum(n - x for x in counts)), min(counts)]


def latest():
    receipt = json.loads(pinned(LAB / 'field/dataset/Receipt.json',
        '3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f'))
    assert receipt['aggregate_complete'] and not receipt['discrepancies']
    assert receipt['cycles'] == list(range(17738, 17750))
    source_check(receipt)
    totals, by_cycle, bounds, times = Counter(), {}, defaultdict(list), []
    for cycle in receipt['cycles']:
        key = f'screens/{cycle}.json'
        row = json.loads(pinned(OP / key, receipt['files'][key]))
        tally, votes, labels = row['counts'], Counter(row['row_counts']), Counter(row['label_totals'])
        n, reported, checked = tally['candidates'], tally['reports'], tally['requested']
        s, m = labels['safety'], votes['MIGRATION']
        assert row['cycle'] == cycle and 1 <= n <= 3
        assert n == votes['matched'] == votes['reference'] == labels.total() == reported + tally['omissions']
        assert not votes['unmatched'] and votes['ballots'] == 12 * n and not tally['holds']
        assert n == row['skipped'] + checked and checked == labels['entry_split_refused'] == row['failed']
        assert row['skipped'] == s + labels['recency']
        assert votes['MACRO_CHIEF'] == votes['approved'] == votes['entered'] == tally['complete'] == 0
        assert row['price_marks'] is True
        totals.update(labels)
        totals.update(reviews=n, reports=reported, checked=checked, migration=m, rug=votes['RUG_GUARD'])
        for name, sets in [('safety_migration', (s, m)), ('safety_report', (s, reported)),
                           ('safety_report_migration', (s, reported, m)), ('checked_migration', (checked, m))]:
            bounds[name].append(overlap(n, *sets))
        by_cycle[cycle] = bounds['safety_report_migration'][-1]
        times.append(row['at'])
    assert times == sorted(times)
    observed = [datetime.fromtimestamp(t, timezone.utc).isoformat(timespec='seconds')
                for t in (times[0], times[-1])]
    assert totals == dict(reviews=31, reports=30, checked=9, migration=28, rug=9,
                          safety=21, recency=1, entry_split_refused=9)
    ranges = {k: [sum(column) for column in zip(*pairs)] for k, pairs in bounds.items()}
    assert ranges == dict(safety_report=[20, 20], safety_report_migration=[17, 20],
                          safety_migration=[18, 21], checked_migration=[6, 9])
    return dict(totals=dict(totals), by_cycle=by_cycle, recorded_utc=observed, **ranges)


def earlier():
    review = json.loads(pinned(EARLIER / 'Agreement.json',
        '1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb'))
    assert review['agree']
    rows = json.loads(pinned(EARLIER / 'Rows.json', review['projection']))
    assert len(rows) == 151 and set(x['cycle'] for x in rows) == set(range(17486, 17546))
    start = datetime(2026, 12, 30, 1, tzinfo=timezone.utc).timestamp()
    assert all(start <= x['at'] < start + 1800 for x in rows)
    assert all(a['at'] <= b['at'] for a, b in zip(rows, rows[1:]))
    markets, stops = defaultdict(list), Counter()
    for row in rows:
        markets[row['asset'], row['pool']].append(row)
        reason = row['quote_reason']
        stops[reason] += 1
        assert row['macro'] is False and row['veto'] is True
        assert row['rug'] is (reason not in {'safety', 'no_sale'})
        assert row['quote'] is (reason == 'verified')
        if reason == 'verified':
            assert row['macro_reason'] == 'cost'
        if not row['migration']:
            assert reason == 'safety'
    assert stops == dict(safety=107, no_sale=10, impact=23, wrong_pool=5, extra_asset=4, bridge=1, verified=1)
    safety = [xs for xs in markets.values() if all(x['quote_reason'] == 'safety' for x in xs)]
    positive = [xs for xs in safety if all(x['migration'] for x in xs)]
    def summarize(series):
        return dict(markets=len(series), reviews=sum(map(len, series)),
                    repeated=sum(len(xs) > 1 for xs in series))
    assert len(markets) == 25 and sum(x['migration'] for x in rows) == 135
    assert sum(x['migration'] and x['quote_reason'] == 'safety' for x in rows) == 91
    assert summarize(safety) == dict(markets=17, reviews=101, repeated=11)
    assert summarize(positive) == dict(markets=8, reviews=85, repeated=7)
    return dict(stops=dict(stops), markets=len(markets), all_safety=summarize(safety),
                all_safety_all_migration=summarize(positive))


def verify():
    return dict(latest=latest(), earlier=earlier())


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
