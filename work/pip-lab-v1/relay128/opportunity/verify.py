"""Bounded, read-only checks for PIP-442. Execute with Python 3.12 -B -I -S."""
from contextlib import redirect_stdout
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]


def load(ref):
    return json.loads((HERE / ref).read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def identify(row):
    return row['hours'], row['window'], row['feed'], row['micro']


def indexed(rows, size):
    result = {identify(r): r for r in rows}
    assert len(result) == len(rows) == size
    return result


def verify():
    if not __debug__ or sys.version_info[:2] != (3, 12) or len(sys.argv) != 1:
        raise RuntimeError('Use Python 3.12 without optimization or additional arguments.')
    owners = load('Owners.json')
    roster = {r['id']: r['file'] for r in owners}
    assert len(owners) == len(roster) == len(set(roster.values())) == 13
    assert roster['opportunity'] == 'reconcile.py' and roster['critic'] == 'critic/Challenge.md'
    for r in owners:
        path = (HERE / r['file']).resolve()
        assert path.is_relative_to(HERE) and path.stat().st_size > 100 and r['task'].strip()
        assert r['id'] == 'opportunity' or path.parent.name == r['id']

    lineage = load('lineage/Manifest.json')
    assert lineage['prior_24h_scope_matches'] == 32
    for ref, expected in lineage['sha256'].items():
        assert (LAB / ref).resolve().is_relative_to(LAB / 'progress50')
        assert digest(LAB / ref) == expected, ref
    source = runpy.run_path(str(HERE / 'reconcile.py'))
    result = source['reconcile']()
    assert load('Result.json') == result
    cases = indexed(result['cases'], 24)
    assert result['reviews'] == 29232 and result['review_counts']['bought'] == 1624
    assert result['missing'] == result['unresolved'] == result['new_sales'] == 0
    for mode, above, full, restart in [('cash',20,0,8),('credited',22,1,10),('gross_bound',24,4,12)]:
        stats = result['summary'][mode]
        assert sum(row['above_cash'] for row in stats.values()) == above
        assert stats['full']['passed'] == full and stats['restart']['passed'] == restart
        for hours in (24,48,72):
            assert any(c['failed'][mode] for c in cases.values() if c['hours'] == hours)

    # Each specialist verifies the original evidence from its own directory.
    for who in sorted(set(roster) - {'lineage','opportunity'}):
        with localcontext(), redirect_stdout(StringIO()):
            runpy.run_path(str(HERE / who / 'check.py'), run_name='__main__')
    for hours, folder in [(24,'day_one'), (48,'day_two'), (72,'day_three')]:
        for k, row in indexed(load(folder + '/Result.json')['cases'], 8).items():
            assert k[0] == hours
            c = cases[k]
            for field in 'sales stops cash fixed commission explicit price_effect cost'.split():
                assert D(c[field]) == D(row[field]), (k, field)
            assert D(row['explicit_cash']) == D(c['credited'])
            assert D(row['gross_cash']) == D(c['gross_bound'])

    breakpoints = indexed(load('breakeven/Result.json')['histories'], 24)
    removals = indexed(load('removals/Result.json')['cases'], 24)
    months = indexed(load('months/Result.json')['accounts'], 24)
    drops = indexed(load('drawdown/Result.json')['accounts'], 24)
    for k,c in cases.items():
        assert D(breakpoints[k]['explicit_fees']) == D(c['explicit']) == D(drops[k]['credits'])
        assert D(breakpoints[k]['full_rebate_cash']) == D(c['credited']) == D(months[k]['credited_all'])
        assert D(drops[k]['refunded']['cash']) == D(c['credited'])
        assert D(drops[k]['booked']['cash']) == D(c['cash'])
        coin, month = c['excluded']['coin'], c['excluded']['month']
        assert coin['removed'] == removals[k]['top'] and coin['remaining'] == removals[k]['retained_sales']
        assert D(coin['credited']) == D(removals[k]['after_rebate'])
        assert D(coin['gross_bound']) == D(removals[k]['gross_ceiling'])
        assert month['removed'] == months[k]['original_peak']
        assert D(month['credited']) == D(months[k]['credited_less_original_peak'])
    sample = load('sample/Result.json')
    assert sample['restart_sale_rows_repeated'] == 234 and sample['restart_sale_rows_added'] == 0
    assert sample['review_counts_across_simulations'] == result['review_counts']
    stress = load('stress/Result.json')
    assert len(stress['pairs']) == 12 and stress['totals']['smaller_quantity'] == 210
    for p in stress['pairs']:
        pair = p['hours'], p['window'], p['feed']
        base, extra = (cases[(*pair,i)] for i in (0,200))
        assert base['sales'] == extra['sales'] == p['event_pairs']
        assert D(extra['credited']) - D(base['credited']) == D(p['quantity_residual'])
        assert D(extra['cash']) - D(base['cash']) == D(p['delta']['cash'])

    # A tie is a failure. Restarts have no count or exclusion gate.
    blocked = source['blocked']
    assert blocked('full',99,8,8,8,8,8) == ['cash','daily','SOL','volume','without_sale','without_coin']
    assert blocked('restart',1,9,8,8,7,7) == []
    assert not source['threshold'](D(8),D(7),D(1))['strictly_possible']
    # A deliberately wrong refund of deleted sales reverses a real outcome.
    bad = cases[48,'full','binance',0]
    exclusion = bad['excluded']['coin']
    assert D(exclusion['cash']) + D(bad['cost']) > 8 > D(exclusion['gross_bound'])
    print('PIP-442 OK | 13 contributors | 24 accounts | 1,624 settled rows | '
          '22 above cash after fee credit | no duration passed across its histories')


if __name__ == '__main__':
    verify()
