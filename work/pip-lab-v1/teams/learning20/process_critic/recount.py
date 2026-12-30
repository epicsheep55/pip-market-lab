"""Independent, retrospective audit. Reads sealed records without importing strategy code."""
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RUN = HERE.parents[2] / 'run01'
PLAN = '359e0bc6cb94e3b1e7e5ecc3207ddf6622a7379fe38446c38a1a299f1d95415b'
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
KEYS = ['02-01', '06-01', '06-08', '08-01', '12-01']


def check(test, why):
    if not test:
        raise ValueError(why)


def read(path, expected):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == expected, 'changed input ' + path.name)
    return raw


def day(stamp):
    return datetime.fromtimestamp(stamp, UTC).date().isoformat()


def group(stamp):
    date = day(stamp)
    return next(k for k, t in zip(KEYS, KEYS[1:]) if '2026-'+k <= date < '2026-'+t)


def verify(book, counts):
    bp, fixed = {'standard': (20, 3100), 'stress': (50, 6200)}[book['scenario']]
    check((book['bps'], book['fee']) == (bp, fixed), 'cost terms')
    rows = book['trades']
    cash, last = 8_000_000, 0
    for d, symbol, buy, sale, reason, stake, ratio, net, balance in rows:
        check(last < d and d + 3600 == buy <= sale, 'sequence')
        check(book['start'] <= day(d)[:7] <= day(sale)[:7] < book['end'], 'period')
        check(stake == min(620000, ((min(cash//10, 820000)-2*fixed)//10000)*10000)
              and stake >= 420000, 'budget')
        check(reason in {'time', 'stop'} and symbol, 'terminal reason')
        # Only a rounded gross multiple is saved. Permit a floor crossing of one microdollar.
        reconstructed = int(stake*ratio*(10_000-bp)**2/100_000_000)-stake-2*fixed
        check(abs(reconstructed-net) <= 1, 'net sale')
        counts['one_microdollar_rounding_differences'] += int(reconstructed != net)
        cash += net
        check(balance == cash, 'settled cash')
        last = sale
    check(book['closed_net'] == cash-8_000_000 and book['n'] == len(rows), 'count and subtotal')
    missing = book['unresolved']
    if missing is not None:
        check(last < missing['decision'] and missing['entry'] == missing['decision'] + 3600
              and missing['unknown'] >= missing['entry'] and book['net'] is None, 'unknown exit')
    else:
        check(book['net'] == cash-8_000_000, 'net')
    best_removed = book['closed_net'] - max(t[7] for t in rows) if len(rows) > 1 else None
    check(book['without_best'] == best_removed, 'winner sensitivity')
    counts['books_checked_including_cost_variants'] += 1
    counts['closed_rows_checked_including_cost_variants'] += len(rows)


def outcome(arm, basket, phase='later', case='standard'):
    found = [o for o in arm['books'][basket]['outcomes']
             if (o['phase'], o['scenario']) == (phase, case)]
    check(len(found) == 1, 'missing or duplicate scenario')
    book = found[0]
    check(book['group'] == basket and book['id'] == arm['arm'], 'identity')
    return book


def intersection(broad, solana):
    def timed_trades(books, only_sol, exact):
        return {(r[0], r[2], r[3]) if exact else r[0] for book in books for r in book['trades']
                if not only_sol or r[1] in ('SOLUSDT', 'SOLUSDC')}
    def shared(only_sol, exact):
        return len(timed_trades(broad, only_sol, exact) & timed_trades(solana, only_sol, exact))
    return {'shared_decision_times_with_closed_purchases': shared(False, False),
            'shared_SOL_decision_times': shared(True, False),
            'shared_SOL_decision_entry_exit_times': shared(True, True),
            'same_quoted_pair_and_interval': len(
                {(r[1], r[2], r[3]) for b in broad for r in b['trades']} &
                {(r[1], r[2], r[3]) for b in solana for r in b['trades']})}


def report():
    check(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    read(HERE/'Plan.md', PLAN)
    receipt = json.loads(read(RUN/'receipt.json', RECEIPT))
    check(sorted(r['worker'] for r in receipt['records']) == list(range(1, 13)), 'roster')
    arms, checked = [], Counter()
    for source in receipt['records']:
        k = source['worker']
        arm = json.loads(read(RUN/f'arm-{k:02d}.json', source['sha']), parse_float=Decimal)
        check(arm['arm'] == k and arm['plan'] == receipt['plan'], 'source')
        arms.append(arm)
    result = {'scope': 'Historical diagnostic, UTC in 2026. No fresh observations or trading authority.',
              'plan_sha256': PLAN, 'receipt_sha256': RECEIPT,
              'checker_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
              'bucket_starts_and_exclusive_end': KEYS}
    for basket in ['majors', 'solana']:
        account_rows, closed, unresolved, crosses, trials = [], Counter(), Counter(), Counter(), defaultdict(list)
        for arm in arms:
            later = outcome(arm, basket)
            previous = outcome(arm, basket, 'validation')
            stressed = outcome(arm, basket, case='stress')
            for book in (later, previous, stressed):
                verify(book, checked)
            check(previous['end'] == later['start'] == stressed['start']
                  and later['end'] == stressed['end'], 'calendar')
            count = Counter(group(r[0]) for r in later['trades'])
            closed.update(count)
            unresolved_day = None
            if later['unresolved']:
                u = later['unresolved']['decision']
                unresolved[group(u)] += 1
                unresolved_day = day(u)
            for k in KEYS[1:4]:
                crosses[k] += sum(day(r[0]) < '2026-'+k <= day(r[3]) for r in later['trades'])
            by_period = [count[k] for k in KEYS[:-1]]
            for name, n in {'full': sum(by_period), 'before_june_1': by_period[0],
                            'from_june_1': sum(by_period[1:]), 'from_june_8': sum(by_period[2:])}.items():
                trials[name].append((n, unresolved_day is None, arm['arm']))
            account_rows.append({'arm': arm['arm'], 'closed_by_period': by_period,
                                 'unresolved_decision_day': unresolved_day,
                                 'later_net_micro_usd': later['net'], 'stress_net_micro_usd': stressed['net'],
                                 'validation_net_micro_usd': previous['net'], 'validation_sales': previous['n'],
                                 'later_SOL_control_micro_usd': later['hold_sol'],
                                 'later_without_best_micro_usd': later['without_best']})
        result[basket] = {
            'closed_by_period': [closed[k] for k in KEYS[:-1]],
            'unresolved_by_period': [unresolved[k] for k in KEYS[:-1]],
            'earlier_decisions_sold_on_or_after_boundary': dict(crosses),
            'coverage': {name: {'known_closes': sum(n for n, _, _ in rows),
                                'max_closes_per_arm': max(n for n, _, _ in rows),
                                'arms_at_least_100_closes': [k for n, _, k in rows if n >= 100],
                                'also_complete_full_path': [k for n, ok, k in rows if n >= 100 and ok]}
                         for name, rows in trials.items()},
            'by_arm': account_rows}
    result['broad_later_vs_solana'] = {
        phase: intersection([outcome(a, 'majors') for a in arms],
                            [outcome(a, 'solana', phase) for a in arms]) for phase in ['validation', 'later']}
    result['audit'] = dict(checked)
    return result


if __name__ == '__main__':
    data = report()
    raw = (json.dumps(data, indent=2, sort_keys=True)+'\n').encode()
    path = HERE/'Recount.json'
    if path.exists():
        check(path.read_bytes() == raw, 'results differ from saved independent count')
    else:
        with path.open('xb') as output:
            output.write(raw)
    for name in ('majors', 'solana'):
        del data[name]['by_arm']
    print(json.dumps(data, indent=2))
