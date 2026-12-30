"""Independent public-aggregate audit. Python 3.12 -B. Never follows source paths in data."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

from economics import CASES, FEE, fits, label, possible, setup

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
DAY = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
hashes = {}


def unique(pairs):
    obj = dict(pairs)
    assert len(obj) == len(pairs)
    return obj


def read(name):
    path = BASE / name
    assert path.resolve().is_relative_to(BASE)
    body = path.read_bytes()
    hashes[name] = sha256(body).hexdigest()
    return json.loads(body, object_pairs_hook=unique) if name.endswith('.json') else body


def digest(name):
    if name not in hashes:
        read(name)
    return hashes[name]


def merge(items):
    if all(type(x) is int and x >= 0 for x in items):
        return sum(items)
    keys = sorted(set().union(*(x.keys() for x in items)))
    return {k: merge([x[k] for x in items if k in x]) for k in keys}


def notices():
    design = read('notice/Design.json')
    assert design['inputs']['trial']['Plan.md'] == digest('notice/Plan.md')
    assert design['inputs']['parent'] == digest('approval_path/Design.json')
    assert design['at'] < DAY + 390 * 60
    rows = []
    for i in range(3):
        note = read(f'notice/Period-{i}.json')
        src = f'approval_path/Block-{i}.json'
        parent = read(src)
        assert note['public'] == digest(src)
        assert parent['pin'] == design['inputs']['parent']
        assert note['method'] == digest('notice/Design.json')
        assert note['i'] == i == parent['index']
        t = DAY + (30 + i * 180) * 60
        assert note['from_utc'] == parent['start'] == t
        assert note['until_utc'] == parent['end'] == t + 10_800
        counts = note['counts']
        assert merge([counts['first'], counts['repeat']]) == counts['all']
        assert set(counts['all']) == {'old', 'sol', 'absent', 'ambiguous', 'unresolved'}
        total = sum(counts['all'].values())
        assert total == parent['result']['approvals']
        assert total == counts['all']['old'] + counts['all']['sol']
        for horizon, group in product(('quarter', 'later'), ('all', 'first', 'repeat')):
            event = parent['result'][horizon][group]
            n = sum(counts[group].values())
            assert sum(event['match'].values()) == n
            assert event['sale_time'].get('unavailable', 0) == n
            assert sum(event['sale_time'].values()) == n
        rows.append(dict(i=i, descriptive=i < 2, approvals=total,
                         first=sum(counts['first'].values()), repeat=sum(counts['repeat'].values()),
                         sol=counts['all']['sol'], old=counts['all']['old']))
    return rows


def sizing():
    summary = read('screen_size/Review-5.json')
    cost = read('first_cost/Summary-5.json')
    audit = read('screen_size/Audited-summary-5.json')
    witness = read('first_cost/Review-whole5.json')
    assert summary['available'] == cost['available'] == witness['verified_blocks'] == 5
    assert audit['source'] == cost['parent'] == digest('screen_size/Review-5.json')
    assert witness['checked'] == digest('first_cost/Summary-5.json')
    assert witness['inputs'] == cost['ids'] and witness['parent_ids'] == summary['ids']
    for study, report in [('screen_size', summary), ('first_cost', cost)]:
        design = read(f'{study}/Design.json')
        assert digest(f'{study}/Design.json') == report['pin']
        assert design['method']['files']['Plan.md'] == digest(f'{study}/Plan.md')
        assert design['at'] < DAY + 7200
    assert read('first_cost/Design.json')['method']['source'] == summary['pin']
    assert summary['pin'] == audit['method'] and cost['pin'] == witness['study']
    costs, scans, rows = [], [], []
    for i in range(5):
        left, right = f'screen_size/Block-{i}.json', f'first_cost/Block-{i}.json'
        screen, block = read(left), read(right)
        assert screen['index'] == block['index'] == i
        assert summary['ids'][i] == block['parent'] == digest(left)
        assert cost['ids'][i] == digest(right)
        assert summary['pin'] == screen['pin'] and cost['pin'] == block['pin']
        assert screen['start'] == block['start'] == DAY + 7200 * (1 + i)
        assert screen['end'] == block['end'] == DAY + 7200 * (2 + i)
        result = screen['result']
        counts = block['counts']
        for group, by_asset in counts.items():
            assert set(by_asset) == {'wrapped', 'usdc', 'elsewhere', 'other'}
            for bucket in by_asset.values():
                assert bucket['n'] == sum(bucket['plans'].values()) == sum(bucket['recorded'].values())
            n = sum(bucket['n'] for bucket in by_asset.values())
            if group == 'all_approvals':
                assert n == result['scan']['approvals'] == by_asset['wrapped']['n']
            else:
                same = result['groups'][group]
                assert n == same['anchors']
                assert merge([v['recorded'] for v in by_asset.values()]) == same['recorded']
                plans = merge([v['plans'] for v in by_asset.values()])
                assert all(int(p[1:]) % 10_000 == 0 for p in plans)
                assert {f'c{int(k[1:]) // 10_000}': v for k, v in plans.items()} == same['cents']
        costs.append(counts)
        scans.append(result)
        rows.append(dict(i=i, reviews=result['scan']['rows'], approvals=result['scan']['approvals'],
                         first=result['groups']['approved']['anchors']))
    assert merge(costs) == cost['counts']
    sums = merge(scans)
    sums['scan']['gap_ceiling'] = max(x['scan']['gap_ceiling'] for x in scans)
    assert sums == summary['summary']
    for key in ('rows', 'approvals', 'pools', 'gap_ceiling', 'periods'):
        assert sums['scan'][key] == audit['counts'][key]
    approved = sums['groups']['approved']
    profile = approved['profiles']['170_both']['fixed']
    assert sum(n for key, n in profile.items() if key.startswith('changed_')) == approved['anchors']
    return rows, sums['scan'], profile, cost


def economics(cost):
    out = {}
    for name, widths in CASES.items():
        rent = setup(widths)
        # Separate algebraic check of all grid boundaries after the exhaustive search.
        low = max(420_000, (85 * (rent + FEE) + 100 * FEE) // 12_000 + 1,
                  (40 * FEE + 999) // 1000)
        high = (820_000_000 - rent - FEE) // 1000
        assert possible(widths) == ((low, high) if low <= high else None)
        for group, asset in product(('all_approvals', 'approved'), ('wrapped', 'usdc')):
            counts = Counter()
            for key, n in cost['counts'][group][asset]['plans'].items():
                counts[label(int(key[1:]), widths)] += n
            assert cost['projections'][group][asset][name] == dict(
                room=counts['proposed'], smaller=counts['smaller'],
                impossible=counts['none'], unknown=counts['unknown'])
            if (group, asset) == ('all_approvals', 'wrapped'):
                out[name] = dict(proposed=counts['proposed'], smaller=counts['smaller'],
                                 none=counts['none'], unknown=counts['unknown'],
                                 min_micro_usd=low, cap_micro_usd=high, setup_nano_usd=rent)
    assert fits(620_000, setup((170, 90)))
    assert not fits(610_947, setup((170, 90)))
    assert fits(610_948, setup((170, 90)))
    return out


def history():
    design = read('channel_trial/Design.json')
    assert design['study'] == digest('channel_trial/Plan.md')
    report = read('channel_trial/Reconciled.json')
    stats = read('channel_trial/Details.json')
    for key in ('channel_trial/Design.json', 'channel_trial/Details.json'):
        assert report['inputs'][key] == digest(key)
    results = report['results']
    units = product(('channel', 'hold'), ('full', 'early', 'late'),
                    ('standard', 'ceiling', 'stress', 'existing', 'free'),
                    ('none', 'JUPUSDT', 'PYTHUSDT', 'RAYUSDT'))
    assert set(results) == set(stats) == {'|'.join(x) for x in units}
    assert len(results) == report['paths']
    start = datetime(2024, 4, 1, tzinfo=UTC)
    end = datetime(2026, 12, 1, tzinfo=UTC)
    for k, v in results.items():
        extra = stats[k]
        assert v['missing'] == extra['held_cost'] == 0
        assert v['ending_cash'] == extra['spendable']
        assert v['without_best'] == extra['without_best_fixed']
        assert v['sales'] == sum(v['reasons'].values()) == extra['counts']['entries']
        if '|full|' in k:
            assert extra['counts']['reviews'] == (end - start).days * 4
    assert sum(v['sales'] for v in results.values()) == report['sales']
    assert sum(v['ending_cash'] > 8_000_000 for v in results.values()) == report['wins']
    full = [v['ending_cash'] for k, v in results.items() if '|full|' in k]
    assert max(full) < 8_000_000 and report['full_wins'] == 0 and not report['qualified']
    out = dict(full=len(full), full_losses=len(full), missing=sum(v['missing'] for v in results.values()))
    for rule in ('channel', 'hold'):
        v = results[rule + '|full|standard|none']
        assert v['ending_cash'] < min(v['passive'].values())
        out[rule] = dict(cash_micro_usd=v['ending_cash'], sales=v['sales'], positive=v['positive'])
    assert out['hold']['cash_micro_usd'] < out['channel']['cash_micro_usd'] < 8_000_000
    return out


def challenge(notice_rows, sizing_rows):
    # Entirely synthetic approvals in minutes after midnight, pool label and warning.
    # These counts fit the two calendars while several rows are shared.
    sample = [(40,'A','old'), (50,'B','sol'), (140,'B','sol'), (183,'B','sol'),
              (225,'B','sol'), (230,'B','old'), (285,'B','sol'), (420,'C','sol'),
              (601,'D',None), (615,'D',None), (628,'D',None)]
    groups = []
    for rows, start, width in [(notice_rows,30,180), (sizing_rows,120,120)]:
        selected = set()
        for row in rows:
            at = start + width * row['i']
            block = [x for x in sample if at <= x[0] < at + width]
            assert len(block) == row['approvals']
            assert len({x[1] for x in block}) == row['first']
            if 'sol' in row:
                for warning in ('sol', 'old'):
                    assert sum(x[2] == warning for x in block) == row[warning]
            selected.update(block)
        groups.append(selected)
    a, b = groups
    assert len(a | b) < len(a) + len(b)
    loss = setup((170, 90)) + 2 * FEE
    return dict(synthetic_shared=len(a & b), synthetic_union=len(a | b),
                synthetic_sum=len(a) + len(b), flat_62_cent_cash_loss_nano_usd=loss)


def main():
    seal = read('teams/brief_review/Seal.json')
    for name, frozen in seal['files'].items():
        assert name in ('Plan.md', 'economics.py') and digest('teams/brief_review/' + name) == frozen
    assert set(seal['files']) == {'Plan.md', 'economics.py'}
    digest('teams/brief_review/check.py')
    note = notices()
    blocks, scan, fixed, cost = sizing()
    evidence = dict(date_utc='2026-12-28', notices=note, sizing=blocks, screen_totals=scan,
                    first_approval_170_both_recorded_rate=fixed,
                    approvals=cost['counts']['all_approvals']['wrapped'],
                    economic_bounds=economics(cost), history=history(), challenge=challenge(note, blocks))
    receipt = json.dumps(hashes, sort_keys=True, indent=2) + '\n'
    evidence['inputs_sha256'] = sha256(receipt.encode()).hexdigest()
    for name, body in [('Inputs.json', receipt), ('Proof.json', json.dumps(evidence, indent=2) + '\n')]:
        output = HERE / name
        if output.exists():
            assert output.read_bytes() == body.encode(), f'Drift in {name}'
        else:
            with output.open('xb') as dest:
                dest.write(body.encode())
    print('Verified', len(hashes), 'inputs and controls. Proof', digest('teams/brief_review/Proof.json'))


if __name__ == '__main__':
    main()
