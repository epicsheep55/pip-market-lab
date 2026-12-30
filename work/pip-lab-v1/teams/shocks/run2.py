"""PIP-210 | freeze method, score once, then reproduce without rewriting."""
from pathlib import Path
from collections import Counter
import sys
import io
import csv
import json
sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import (HERE, LAB, H, WINDOWS, NAMES, digest, json_bytes, raw, checked_inputs,
                     emit, csv_bytes, require, now, original_rules, load, start, timestamp)
from model import COST, POLICIES, START, TICKET, review, replay

SOURCES = {'../../run01/arm-11.json': '1829065ef9e2a4b2990f5471f7bb394b23e12bea351431a5e888d316a0712ac6',
           '../later_prices/Sales.csv': 'b6aa5e4527e388bebc3dac07dd93d93d1c2b83c47f39d4651c1c3d15df9538b0',
           '../later_prices/Accounts.csv': '6856d17fcb4be4e358ba036f5977d9c5233f2444b8ca6b40759b8fed97790c02'}
CODE = ('run2.py', 'Revision.md', 'Seal.json', 'Score.log', 'Started.json', 'archive.py', 'model.py', 'run.py', 'examples.py', 'Protocol.json')


def check_reference(core):
    """Verify original Adaptive mix up to the first sizing departure, without importing old outcomes."""
    past = json.loads(raw(LAB/'run01/arm-11.json', SOURCES['../../run01/arm-11.json']))
    tests = {}
    for row in past['books']['majors']['outcomes']:
        if row['group'] != 'majors':
            continue
        phase = row['phase']
        cost = {'stress': 'higher'}.get(row['scenario'], row['scenario'])
        index = f'{phase}|{cost}|adaptive'
        rec = core[index]
        original = row['trades']
        change = next((i for i, x in enumerate(original) if x[5] != TICKET), len(original))
        previous = [x[:5]+[x[7]] for x in original[:change]]
        require(previous == rec['sales'][:change], 'adaptive history deviated ' + index)
        if change == len(original):
            require(previous == rec['sales'] and row['net'] == rec['net'], 'old net ' + index)
        else:
            require(len(rec['sales']) == change, 'admissions after first underfunding ' + index)
        tests[index] = dict(previous_sales=len(original), matched_fixed_size=change,
                            original_size_changed_at=original[change][0] if change < len(original) else None)
    csvfiles = {file: list(csv.DictReader(io.StringIO(raw(HERE/file, pin).decode('utf-8-sig'))))
                for file, pin in SOURCES.items() if file.endswith('.csv')}
    for row in csvfiles['../later_prices/Accounts.csv']:
        if row['case'] != 'small':
            continue
        fee = row['rate']
        index = f'extension|{fee}|adaptive'
        rec = core[index]
        data = csvfiles['../later_prices/Sales.csv']
        previous = [[int(x['decision']), x['symbol'], int(x['purchase']), int(x['sale']), x['reason'],
                     int(x['calendar_net'])] for x in data
                    if x['case']=='small' and x['rate']==fee and x['funded']=='True']
        require(previous == rec['sales'] and int(row['net']) == rec['net'], 'later adaptive ' + fee)
        tests[index] = dict(previous_sales=int(row['n']), matched_fixed_size=len(previous),
                            original_size_changed_at=None)
    require(len(tests) == 12, 'prior coverage')
    return tests


def screenings(core, diagnostics):
    summary = {}
    for key in WINDOWS:
        start_key = key+'|standard|'
        record = diagnostics[start_key + 'recovery']
        high = diagnostics[key+'|higher|recovery']
        others = [core[start_key+r] for r in POLICIES if r != 'recovery']
        complete = all(x['net'] is not None for x in others) and all(
            not x['unresolved'] and not x['counts'].get('missing_entry', 0) for x in (record, high))
        paired = record['paired']
        criteria = {'prices_complete': complete,
                    'hundred_standard_sales': record['sales'] >= 100,
                    'standard_above_cash_and_comparisons': complete and
                        all(record['closed_net'] > x['net'] for x in others),
                    'robust_to_one_winner': complete and record['omissions']['sale']['funded']
                        and record['omissions']['sale']['remaining_net'] > 0,
                    'profitable_higher': complete and high['closed_net'] > 0,
                    'paired_advantage_when_matched': paired['n'] > 0 and not paired['peer_unpriced']
                        and paired['net_gap'] > 0}
        summary[key] = dict(criteria=criteria, all_met=all(criteria.values()))
    required = ('validation', 'later', 'extension')
    return dict(by_window=summary, required=required,
                historical_screen=all(summary[key]['all_met'] for key in required),
                unseen_observations=False, actual_trades=0, eligible_for_trading=False)


def summary_row(identity, d):
    details = dict(identity)
    for k in ('end', 'sales', 'wins', 'losses', 'flat', 'gross', 'fixed', 'proportional', 'closed_net',
              'distinct_entry_hours', 'positive_months', 'negative_months', 'flat_months', 'peak_open',
              'stops', 'opening_gaps', 'delayed_hurdle_failed', 'position_hours'):
        details[k] = d[k]
    details.update(settled_fall=d['settled_fall']['maximum'], marked_fall=d['marked_fall']['maximum'],
                   missing_entry=d['counts'].get('missing_entry',0), unpriced=d['unresolved'] is not None,
                   refusals=d['counts'].get('budget',0), paired=d['paired']['n'],
                   paired_gap=d['paired']['net_gap'])
    for reason in ('sale','month','asset'):
        details['without_best_'+reason] = d['omissions'][reason]['remaining_net']
    return details


def compute(pins, pairs):
    bars, coverage = load(pins, pairs)
    rules = original_rules()
    initial, end = map(start, WINDOWS['full'])
    reviews = {d: review(bars, d, rules) for d in range(initial, end, 6*H)}
    log = []
    for d, r in reviews.items():
        log.append(dict(decision=timestamp(d), complete=r['complete'], fallen=r['falling'],
                        broad=r['broad'], depressed=r['before_flip'], still_sell=r['non_reversing'],
                        ordered_candidates=' '.join(r['recovery']), adaptive=' '.join(r['adaptive'])))
    for window, (left, right) in WINDOWS.items():
        rows = [r for d, r in reviews.items() if start(left) <= d < start(right)]
        coverage['overlapping_windows'][window].update(
            incomplete_reviews=sum(not r['complete'] for r in rows),
            broad_reviews=sum(r['broad'] for r in rows),
            depressed_names=sum(r['before_flip'] for r in rows),
            signal_reviews=sum(bool(r['recovery']) for r in rows),
            signal_names=sum(len(r['recovery']) for r in rows))
    core, diag = {}, {}
    sales, accounts, months = [], [], []
    for window, (left, right) in WINDOWS.items():
        a, b = start(left), start(right)
        for fee in COST:
            original = []
            for rule in POLICIES:
                key = '|'.join((window, fee, rule))
                identity = dict(window=window, cost=fee, rule=rule)
                core[key], diag[key], ledger, monthly, buys = replay(bars, reviews, a, b, rule, fee, original)
                if rule == 'recovery':
                    original = buys
                sales.extend(dict(**identity, **entry) for entry in ledger)
                months.extend(dict(**identity, **entry) for entry in monthly)
                accounts.append(summary_row(identity, diag[key]))
                require(diag[key]['end'] is not None, 'unresolved account ' + key)
                require(sum(x['net'] for x in monthly) == core[key]['net'], 'monthly mismatch ' + key)
                require(sum(x['net'] for x in ledger) == diag[key]['closed_net'], 'ledger mismatch ' + key)
                require(sum(t['gross'] - t['fixed'] - t['proportional'] for t in ledger)
                        == diag[key]['closed_net'], 'gross mismatch ' + key)
    check = check_reference(core)
    tests = screenings(core, diag)
    require(len(core) == 90 and len(months) == 1008, 'path count')
    return {'Core.json': json_bytes(core, compact=True), 'Diagnostics.json': json_bytes(diag),
            'Coverage.json': json_bytes(coverage), 'Comparison.json': json_bytes(check),
            'Screen.json': json_bytes(tests), 'Sales.csv': csv_bytes(sales),
            'Accounts.csv': csv_bytes(accounts), 'Monthly.csv': csv_bytes(months),
            'Reviews.csv': csv_bytes(log)}


def bind():
    pins, pairs = checked_inputs()
    for f, h in SOURCES.items():
        raw(HERE/f, h)
        pins[f] = h
    implementation = {k: digest(raw(HERE/k)) for k in CODE}
    return dict(method=implementation, data=pins, python=sys.version.split()[0]), pairs


def main(args):
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, 'use Python 3.12 -I -B -S')
    require(args and args[0] in ('freeze', 'score', 'repeat'), 'freeze | score <hash> | repeat <hash>')
    bound, pairs = bind()
    if args == ['freeze']:
        import examples
        examples.synthetic()
        if not (HERE/'Seal2.json').exists():
            emit('Seal2.json', json_bytes(dict(utc=now(), **bound)), False)
        seal = raw(HERE/'Seal2.json')
        before = json.loads(seal)
        require(all(before[k] == bound[k] for k in bound), 'method changed after seal')
        print('Sealed', digest(seal))
        return
    require(len(args) == 2, 'method hash required')
    locked = json.loads(raw(HERE/'Seal2.json', args[1]))
    require(all(locked[k] == bound[k] for k in bound), 'unsealed changes')
    repeat = args[0] == 'repeat'
    if not repeat:
        emit('Started2.json', json_bytes(dict(utc=now(), seal=args[1])), False)
    started = json.loads(raw(HERE/'Started2.json'))
    require(started['seal'] == args[1] and locked['utc'] <= started['utc'], 'start receipt')
    results = compute(bound['data'], pairs)
    hashes = {f: emit(f, data, repeat) for f, data in results.items()}
    if repeat:
        r = json.loads(raw(HERE/'Receipt2.json'))
        require(r['outputs'] == hashes and r['seal'] == args[1] and r['utc'] >= started['utc'],
                'repeat discrepancy')
    else:
        emit('Receipt2.json', json_bytes(dict(utc=now(), seal=args[1], outputs=hashes)), False)
    print(('Verified' if repeat else 'Scored'), digest(raw(HERE/'Receipt2.json')), hashes['Core.json'])


if __name__ == '__main__':
    main(sys.argv[1:])
