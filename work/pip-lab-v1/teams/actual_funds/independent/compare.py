"""Read only published summaries. Count each mapped field once, including lists."""
import hashlib
import json
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
counts = Counter()


def load(filename):
    return json.loads((HERE / filename).read_text(encoding='utf-8-sig'))


def sha(filename):
    return hashlib.sha256((HERE / filename).read_bytes()).hexdigest()


def verify(block, field, value, reference):
    if field == 'worst_year_end_drop_pct':
        assert abs(value - reference) < 0.00001, (block, field, value, reference)
    else:
        assert value == reference, (block, field, value, reference)
    counts[block] += 1


def compare(block, data, target, pairs):
    for key, original in pairs.items():
        verify(block, key, data[key], target[original])


def run():
    counts.clear()
    main, ext = load('Audit.json'), load('Further.json')
    report, late = load('../Results.json'), load('../late_start/Results.json')
    assert main['plan_sha256'] == sha('../Plan.md') == report['hashes']['plan']
    assert report['hashes']['model'] == sha('../study.py')
    assert main['program_sha256'] == sha('check.py')
    assert main['scope_sha256'] == sha('Scope.md')
    for file, expected in ext['hashes'].items():
        if file != 'inputs':
            assert sha(file) == expected
    for source, key in [('zero', 'free'), ('base', 'base'), ('stress', 'stress')]:
        a, b, c = main[source], ext[source], report['outcomes'][key]
        verify('ticket', 'flat', c['small']['flat'], a['eight_dollar_immediate_liquidation'])
        for fund in ('SPMO', 'MTUM', 'IVV'):
            row = c[fund]
            compare('static', row, a['retained'][fund], dict(
                first='first', years_1_5='first_half', years_6_10='second_half', losses='fresh_losses',
                fresh_hits='fresh_hits', best='best_fresh', best_year='largest_year', worst='worst_fresh',
                worst_year_end_drop_pct='annual_drawdown_pct', without_best='no_best_120',
                at120='at_120', at126='at_126', h1_added='gain_2026'))
            verify('static', 'closing_range', row['closing_range'], a['rounding'][fund]['range_120'])
            compare('nport', row['h1_months'], a['h1_months'][fund], dict(
                crossed='monthly_gains_at_least_4000', losses='monthly_losses', worst='worst',
                month='worst_month'))
            cash = a['reserves'][fund]
            compare('payments', row['spending'], cash, dict(start='savings', funded_by_year='installments',
                    bills='paid', paid='withdrawn', first_miss='first_miss', ending='ending',
                    low='minimum_remaining', net_investment='investment_gain',
                    earned_after_saving='spending_period_gain'))
            verify('payments', 'breached', row['spending']['breached'], bool(cash['under_principal']))
            verify('payments', 'depleted', row['spending']['depleted_savings'], -cash['change_from_savings'])
            if fund in b['market']:
                m = b['market'][fund]
                for field in ('years_6_10', 'half_only', 'from_2021_through_june'):
                    verify('market', field, row['market'][field], m[field])
                if 'ten_year_estimate' in m:
                    verify('market', 'annualized', row['market10_estimate'], m['ten_year_estimate'])
            else:
                assert 'market' not in row and 'market10_estimate' not in row
            compare('postponed', late[key][fund], b['late'][fund], dict(
                before='opening', paid_through_june='spent', cash_left='cash_left', total='june_wealth',
                change='versus_opening', investment_gain='investment_gain',
                foregone_plus_charge='difference_after_payments', low_month='nport_min_month',
                low='nport_min_wealth', monthly_reconciliation='nport_june_vs_primary'))
            verify('postponed', 'funded', late[key][fund]['funded'], b['late'][fund]['earmarked'] / 4000)
        for delay, policy in [('1', 'same_close'), ('2', 'delayed')]:
            ours = a[policy]
            for length, metric in [('10', 'at_120'), ('11', 'at_126')]:
                out = c['lag'][delay][length]
                verify('rotation', 'switch_years', out['switch_years'],
                       [y for y in ours['switch_years'] if y < int(length) + 2016])
                verify('rotation', 'switches', out['switches'], ours[length]['switches'])
                verify('rotation', 'out', out['out'], ours['outcomes'][metric])
                verify('rotation', 'immediate', out['fees_at_switch'], b['switch_charges'][delay][length])
                verify('rotation', 'compounded', out['compounded_switch_cost'],
                       ours[length]['loss_from_switch_costs'])
                for fund in ('SPMO', 'MTUM'):
                    verify('rotation', fund, out['edge'][fund], ours[length]['difference_vs_static'][fund])
    return dict(checked=dict(counts), total=sum(counts.values()), mismatches=0,
                digests={p: sha(p) for p in ('compare.py', 'Audit.json', 'Further.json',
                                             '../Results.json', '../late_start/Results.json')})


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
