"""Offline selection sensitivity. Run with Python -B -X utf8. JSON to stdout only.

Each row is a frozen illustration. No cross-file joins, replacement trades or
joint path reconstruction. Solana's numerical cutoff and hard ballot identities
are NOT specified by the six authorized sources. The >=10 rule below is a
conditional scenario there. Release.md explicitly states it for public spot.
"""
import csv
import json
from collections import Counter
from decimal import Decimal as D
from itertools import combinations
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
REPLAY = ROOT / 'outputs/Pip-Market-Replay'
SPOT = ROOT / 'outputs/Pip-Markets'
STRESS = ('price_model_net_usd', 'one_pct_worse_usd', 'locked_deposits_net_usd')
FLAGS = ('current', 'tight', 'price_filter', 'repeat_filter')


def read_table(path, key):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    assert rows and all(r[k] for r in rows for k in key)
    assert len({tuple(r[k] for k in key) for r in rows}) == len(rows)
    return rows


def stats(rows):
    totals = {k: sum((D(r[k]) for r in rows), D(0)) for k in STRESS}
    return dict(n=len(rows), cycles=[r['cycle'] for r in rows], net_usd=totals,
                price_mean_usd=totals[STRESS[0]] / len(rows) if rows else None)


def screen(rows):
    # One actual non-veto YES becomes NO in EACH review. Others are held fixed.
    remove = [r for r in rows if int(r['yes']) - 1 < 10]
    keep = [r for r in rows if int(r['yes']) - 1 >= 10]
    full, lost, kept = map(stats, (rows, remove, keep))
    for k in STRESS:
        assert full['net_usd'][k] == lost['net_usd'][k] + kept['net_usd'][k]
    result = dict(before=full, removed=lost, retained=kept)
    if keep:
        # Equal-coverage reference distribution, just a description of this log.
        alternatives = [stats(group)['net_usd'][STRESS[0]]
                        for group in combinations(rows, len(keep))]
        obs = kept['net_usd'][STRESS[0]]
        result['same_count_subsets'] = dict(
            count=len(alternatives), expected_usd=sum(alternatives) / len(alternatives),
            better=sum(v > obs for v in alternatives), equal=alternatives.count(obs),
            worse=sum(v < obs for v in alternatives))
    return result


def role_witnesses():
    # Synthetic 12 seats, 2 mandatory YES and discretionary A-J. Name counts
    # alone cannot identify pivotal roles. Values are the ten ordinary NO sets.
    def counts(no_sets):
        return [sum(role not in pair for pair in no_sets) for role in 'ABCDEFGHIJ']
    concentrated = counts(['AB'] * 5)
    dispersed = counts(['AB', 'CD', 'EF', 'GH', 'IJ'])
    assert concentrated == [0, 0] + [5] * 8 and dispersed == [4] * 10
    return dict(concentrated=concentrated, dispersed=dispersed,
                explanation='Blocked exact tens by named role A-J. Neither 11 is blocked.')


def public_control(events, archive):
    """Same signal row only. Confirm recorded net signs from its own ask and bid."""
    table = Counter()
    gains = []
    for r in events:
        y = int(r['yes'])
        assert y in (10, 11, 12)
        assert D(r['minimum' if archive else 'minimum_usdt']) > D('.82')
        if archive and r['state'] == 'waiting':
            assert r.get('change') is None and r.get('bid') is None
            table[f'pending_{y}'] += 1
            continue
        if archive:
            assert r['state'] == 'measured' and r['mark'] > r['at']
        else:
            assert int(r['wait']) == 0 and D(r['seconds']) > 0
        ask, bid = D(r['ask']), D(r['bid'])
        assert ask > 0 and bid > 0
        observed = D(r['change' if archive else 'modeled_net_pct'])
        recomputed = 100 * (D('.998') * bid / ask - 1)
        assert abs(recomputed - observed) <= D('0.00000051')
        assert observed * recomputed > 0
        table[f'measured_{y}'] += 1
        if observed > 0:
            gains.append((r['symbol'], y, observed))
    return dict(counts=table, measured_gains=gains,
                missed_gains=sum(y == 10 for _, y, _ in gains))


def main():
    method = (REPLAY / 'Method.md').read_text(encoding='utf-8-sig')
    release = (SPOT / 'Release.md').read_text(encoding='utf-8-sig')
    assert 'zero confirmed fills' in method and 'All twelve voters' in method
    assert 'at least ten YES votes' in release and 'its own twelve workers' in release
    rows = read_table(REPLAY / 'Reviews.csv', ('cycle',))
    assert [int(r['yes']) for r in rows] == [10, 10, 10, 10, 11, 11, 10]
    assert all(D(r[k]) < 0 for r in rows for k in STRESS)
    assert all(r[f] in ('True', 'False') for r in rows for f in FLAGS)
    screens = {'prior': screen(rows)}
    screens.update({f: screen([r for r in rows if r[f] == 'True']) for f in FLAGS})
    expected = [('prior', 7, '0.35580'), ('current', 6, '0.35134'),
                ('tight', 4, '0.12465'), ('price_filter', 4, '0.27809'),
                ('repeat_filter', 5, '0.32542')]
    for flag, n, amount in expected:
        orig = screens[flag]['before']
        assert orig['n'] == n and round(orig['net_usd'][STRESS[0]], 5) == -D(amount)
        assert ('−$' + amount) in method
    assert screens['prior']['retained']['cycles'] == ['7386', '7436']
    assert screens['current']['retained']['cycles'] == ['7436']
    assert screens['tight']['retained']['price_mean_usd'] is None
    for entry in rows:
        entry['yes'] = int(entry['yes'])
    cells = sum(r['yes'] for r in rows)
    pivotal = {m: sum(y if y == 10 else m for y in (r['yes'] for r in rows))
               for m in range(4)}
    assert cells == 72 and list(pivotal.values()) == [50, 52, 54, 56]
    spot8 = read_table(SPOT / 'Eight.csv', ('symbol', 'snapshot_utc'))
    archive = json.loads((ROOT / 'work/pip-market-qa/check-c2.json').read_text(
        encoding='utf-8-sig'), parse_float=D)['events']
    assert len({(r['symbol'], r['at']) for r in archive}) == len(archive)
    eight = public_control(spot8, False)
    c2 = public_control(archive, True)
    assert eight['counts'] == {'measured_10': 4, 'measured_11': 4}
    assert c2['counts'] == {'measured_10': 11, 'measured_11': 5, 'measured_12': 4,
                            'pending_10': 2, 'pending_11': 1}
    assert [(s, y) for s, y, _ in eight['measured_gains']] == [('TAOUSDT', 10)]
    assert sorted((s, y) for s, y, _ in c2['measured_gains']) == [('TAOUSDT', 11), ('TAOUSDT', 12)]
    days = read_table(SPOT / 'Days.csv', ('symbol', 'decision_utc'))
    assert 'yes' not in days[0]
    print(json.dumps(dict(
        scope='Seven modeled losses. No confirmed fills. Frozen screen flags. No joins or replacements.',
        solana_scenario='If cutoff >=10, one ordinary affirmative flipped per row. Hard veto failure blocks each affected row if required. No named ballots.',
        surviving_if_cutoff={c: sum(r['yes'] - 1 >= c for r in rows) for c in (9, 10)},
        by_screen=screens,
        selected=[{k:r[k] for k in ('asset', 'utc', 'cycle', 'yes', 'current', 'two_new_accounts', STRESS[0])} for r in rows],
        yes_cells=cells, pivotal_if_m_hard_yes_roles_at_10=pivotal,
        hypothetical_two_mandatory=role_witnesses(),
        separate_spot_controls=dict(eight=eight, c2=c2,
            days_without_ballots=len(days), days_price_qualified=sum(int(r['qualified']) for r in days))
    ), default=str, indent=2))


if __name__ == '__main__':
    main()
