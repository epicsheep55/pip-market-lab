"""PIP-443. Rebuild the exact frequency table from the closed sale ledgers."""
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parents[1] / 'progress50'
ROUNDS = {24: (47, 'PIP-388', 'new'), 48: (61, 'PIP-433', 'delayed'),
          72: (59, 'PIP-426', 'delayed')}
START = datetime(2025, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
MONTHS = sorted({(START + timedelta(days=i)).strftime('%Y-%m')
                 for i in range((END - START).days)})
SLOTS = [(START + timedelta(hours=6*i)).strftime('%Y-%m-%dT%H:%MZ')
         for i in range((END - START).days * 4)]
PAIRS = [(f, m) for f in ('kucoin', 'binance') for m in ('0', '200')]
DEN = 1 << len(MONTHS)
UNITS = 10 ** 12
PINS = {
    'ops/Seventeenth.json': 'c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a',
    'ideas/round47/Monthly.csv': '181c11453e59f151f6dc649a5559dde16859c671df788c80890190c88aca561c',
    'ideas/round47/Reviews.csv': '0698461e31ba1e365044c030cfa451f1fa6877fb020927f7b820a5f8f174c036',
    'ideas/round61/Monthly.csv': '65ee3b5220ad26a8d663362ea8c64e0c67e3481a4fef31955c82a323fc9c240e',
    'ideas/round61/Reviews.csv': '959bb90c7ff90b5f62aff937bd8027c3c0131fd76d44e625a9d0ea1a58bb3527',
    'ideas/round59/Monthly.csv': '8a0d466d29951534b9db55c3634025d1f3c0f76d5a4a5d54dc0462e72ca08f8e',
    'ideas/round59/Reviews.csv': '76978f84cf988dd79cfb03e5e3d3a46b41fb615b673806fdc989002f554eec5a',
}
FROZEN = '77934003763381efbf8531ff66b5580640c93b16ccf2ee1c2261d3e35d48d401'
WORKERS = 'lineage calendar cash controls critic overlap serial cross precision individual global selection'.split()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    check(0 < path.stat().st_size < 1_000_000, f'unexpected size of {path.name}')
    return sha256(path.read_bytes()).hexdigest()


def integer(s):
    x = D(s) * UNITS
    check(x.is_finite() and x == int(x), 'loss of stored precision')
    return int(x)


def usd(value):
    return format(D(value) / UNITS, '.12f')


def frequency(count):
    return format(100 * D(count) / DEN, '.4f')


def tails(columns):
    # Index i encodes a common sign vector. A set bit negates that month.
    size = 1 << len(columns[0])
    totals = list(map(sum, columns))
    maximum = None
    own = []
    ties = []
    leader = totals.index(max(totals))
    for i, column in enumerate(columns):
        signed = [0]
        for x in column:
            signed = [s + x for s in signed] + [s - x for s in signed]
        check(len(signed) == size and signed[0] == totals[i] == -signed[-1], 'mask alignment')
        own.append(sum(x >= totals[i] for x in signed))
        ties.append(signed.count(totals[i]))
        if i == leader:
            leading = signed
        maximum = signed if maximum is None else list(map(max, signed, maximum))
    ordered = sorted(maximum)
    family = [size - bisect_left(ordered, x) for x in totals]
    check(all(1 <= a <= b <= size for a, b in zip(own, family)), 'tail order')
    check(all(family[i] >= family[j] for i, a in enumerate(totals)
              for j, b in enumerate(totals) if a <= b), 'threshold order')
    additional = [i for i, x in enumerate(maximum) if x >= totals[leader] > leading[i]]
    check(len(additional) == family[leader] - own[leader], 'unexplained maximum')
    return own, family, ties, additional


def controls():
    cases = [
        ([[2, 1], [2, 1]], [1, 1], [1, 1]),
        ([[2, 1], [-2, -1]], [1, 4], [2, 4]),
        ([[2, 0], [0, 0]], [2, 4], [2, 4]),
        ([[2, -1], [-1, 2]], [2, 2], [3, 3]),
        ([[2, 1], [0, 1]], [1, 2], [1, 3]),
        ([[1, 1], [4, 1]], [1, 1], [2, 1]),
    ]
    for columns, own, family in cases:
        check(tails(columns)[:2] == (own, family), 'synthetic control failed')
    return len(cases)


def compare_independent(columns, own, family, ties, extra):
    # The two worker tallies use split-half subset sums and pruned subset unions.
    check(own == [16229, 18682, 10738, 13583, 3707, 4182, 3925, 4349, 1795, 1987, 3062, 3376]
          and ties == [1] * 12, 'independent individual counts or ties')
    check(family[8] == 1797 and extra == [0xa1b1, 0xe1b1], 'independent maximum count')
    # Recheck every family threshold by changing just one month per step.
    totals = list(map(sum, columns))
    limits = sorted(totals)
    check(len(set(limits)) == 12, 'unexpected threshold tie')
    histogram = Counter()
    scores = totals[:]
    deltas = [[-2 * x for x in v] for v in zip(*columns)]
    sign = [1] * len(deltas)
    histogram[bisect_right(limits, max(scores))] += 1
    for step in range(1, DEN):
        bit = (step & -step).bit_length() - 1
        scores = [x + sign[bit] * d for x, d in zip(scores, deltas[bit])]
        sign[bit] *= -1
        histogram[bisect_right(limits, max(scores))] += 1
    check([sum(count for reached, count in histogram.items() if reached > limits.index(t))
           for t in totals] == family, 'alternative traversal failed')


def historical():
    receipt = 'ops/Seventeenth.json'
    check(digest(HISTORY / receipt) == PINS[receipt], 'historic receipt changed')
    pins = dict(PINS)
    originals = json.loads((HISTORY / receipt).read_bytes())['inputs']

    def table(run, name):
        key = f'ideas/round{run}/{name}.csv'
        if key not in pins:
            pins[key] = originals[key]
        path = HISTORY / key
        check(digest(path) == pins[key], 'input changed ' + key)
        rows = list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
        full = [r for r in rows if r['window'] == 'full']
        check({(r['feed'], r['micro']) for r in full} == set(PAIRS), 'account mismatch')
        return full

    summary = table(61, 'Durations')
    check(len(summary) == 12 and len(MONTHS) == 16 and DEN == 65536, 'wrong scope')
    rows, columns = [], []
    flows = Counter()
    statuses = Counter()
    for h, (run, study, prefix) in ROUNDS.items():
        datasets = [table(run, name) for name in ('Accounts', 'Sales', 'Monthly', 'Reviews')]
        for feed, charge in PAIRS:
            def matches(x):
                return (x['feed'], x['micro']) == (feed, charge)

            account, sales, months, reviews = [[x for x in data if matches(x)] for data in datasets]
            original, = account
            fixed, = [x for x in summary if matches(x) and int(x['hours']) == h]
            check(fixed['strategy'] == study and fixed['passed'] == '0', 'wrong strategy or status')
            check(all(D(original[x]) == 0 for x in ('missing', 'unresolved', 'outstanding_debit'))
                  and not original['problem'], 'unmatched prices or unsettled debit')
            check([r['decision'] for r in reviews] == SLOTS, 'review calendar changed')
            counts = Counter(r['status'] for r in reviews)
            check(set(counts) <= {'bought', 'blank', 'busy', 'close', 'open', 'late'}, 'unknown review')
            check(counts['open'] == int(original['refused_open']) and
                  counts['close'] == int(original['refused_close']), 'refusal count')
            statuses.update(counts)
            check([(r['decision'], r['symbol']) for r in reviews if r['status'] == 'bought'] ==
                  [(r['decision'], r['symbol']) for r in sales], 'unmatched purchase')
            check(len(sales) == int(original['sales']) == int(fixed['sales']), 'sale count')
            check([m['month'] for m in months] == MONTHS, 'monthly calendar changed')
            last, cash = START, 8 * UNITS
            closed, profits = Counter(), Counter()
            debits, credits, positions = [], [], []
            for s in sales:
                decision, entry, exit_ = [datetime.fromisoformat(s[x]) for x in ('decision', 'entry', 'exit')]
                check(all(s[x].endswith('Z') for x in ('decision', 'entry', 'exit')), 'UTC required')
                check(last <= decision and entry == decision + timedelta(hours=1)
                      and entry <= exit_ < END, 'chronology')
                last = exit_
                lag = exit_ - entry
                check((s['reason'] == 'time' and lag == timedelta(hours=h)) or
                      (s['reason'] == 'stop' and lag < timedelta(hours=h)), 'sale rule')
                debit, credit, net = [integer(s[x]) for x in ('debit', 'credit', 'net')]
                check(0 < debit <= integer(s['cap']) <= integer('.62') and credit > 0
                      and D(s['units']) > 0 and net == credit - debit, 'sale cash or size')
                cash += net
                check(cash == integer(s['settled']), 'settled cash')
                month = exit_.strftime('%Y-%m')
                closed[month] += 1
                profits[month] += net
                flows[(s['symbol'], s['entry'], s['exit'])] += 1
                debits.append(debit)
                credits.append(credit)
                positions.append((s['entry'][:7], month))
            col = [profits[m] for m in MONTHS]
            check([integer(m[prefix+'_net']) for m in months] == col and
                  [int(m[prefix+'_sales']) for m in months] == [closed[m] for m in MONTHS],
                  'stored monthly record differs from sales')
            check(sum(col) == integer(fixed['net']) == cash - 8*UNITS and
                  cash == integer(fixed['cash']) == integer(original['cash']) ==
                  integer(original['remaining_cash']) and sum(debits) == integer(fixed['debit']),
                  'account reconciliation')
            check(sum(closed[m] == 0 for m in MONTHS) == int(fixed['empty_months']), 'zero-sale month')
            columns.append(col)
            rows.append(dict(feed=feed, hours=h, extra_micro_usd_per_side=int(charge),
                             study=study, sales=len(sales), reviews=dict(counts),
                             stops=sum(s['reason']=='stop' for s in sales),
                             crosses_month=sum(a != b for a, b in positions),
                             debit_min_usd=usd(min(debits)), debit_max_usd=usd(max(debits)),
                             total_debit_usd=usd(sum(debits)), total_credit_usd=usd(sum(credits)),
                             end_usd=usd(cash), net_usd=usd(sum(col)), positive_months=sum(x>0 for x in col),
                             first_12_net_usd=usd(sum(col[:12])), final_4_net_usd=usd(sum(col[12:])),
                             month_sales=[closed[m] for m in MONTHS], month_net_usd=list(map(usd, col))))
    return rows, columns, pins, statuses, flows


def compute():
    check(sys.version_info[:2] == (3, 12), 'requires Python 3.12')
    check(digest(HERE / 'Scope.md') == FROZEN, 'scope changed')
    tests = controls()
    rows, columns, pins, statuses, flows = historical()
    own, family, ties, extra = tails(columns)
    compare_independent(columns, own, family, ties, extra)
    for i, row in enumerate(rows):
        row.update(own_count=own[i], own_ties=ties[i], family_count=family[i],
                   own_pct=frequency(own[i]), family_pct=frequency(family[i]))
    crossed = []
    for mask in extra:
        flipped = [i for i in range(len(MONTHS)) if mask & (1 << i)]
        levels = [sum(c) - 2 * sum(c[i] for i in flipped) for c in columns]
        peak = rows[levels.index(max(levels))]
        crossed.append(dict(negated=[MONTHS[i] for i in flipped], feed=peak['feed'],
                            hours=peak['hours'], extra_micro_usd_per_side=peak['extra_micro_usd_per_side'],
                            max_signed_usd=usd(max(levels))))
    fee_order = sum(x > y for a, b in zip(columns[::2], columns[1::2]) for x, y in zip(a, b))
    check(fee_order == 96 and sum(r['crosses_month'] for r in rows) == 62, 'critic checks')
    check(sum(statuses.values()) == 23376 and sum(flows.values()) == 1390 and
          len(flows) == 463 and len({k[:2] for k in flows}) == 236, 'overlap checks')
    return dict(task='PIP-443', decision='hold', new_sales=0, live_authority=False,
                interpretation='Descriptive sign counts only. Joint month symmetry is unsupported.',
                source_sha256=pins, frozen_scope_sha256=FROZEN, synthetic_checks=tests,
                months_utc=MONTHS, sign_patterns=DEN, comparison='inclusive >= observed net USD',
                reference_pct=5, own_at_or_below_5=sum(x*20 <= DEN for x in own),
                family_at_or_below_5=sum(x*20 <= DEN for x in family),
                family_at_or_below_5_and_100_sales=sum(x*20 <= DEN and r['sales'] >= 100
                                                       for x,r in zip(family,rows)),
                base_above_extra_month_groups=fee_order,
                additional_masks_at_largest_observed=crossed,
                review_counts=dict(statuses), sold_rows=sum(flows.values()), unique_symbol_entry_exit=len(flows),
                unique_symbol_entry=len({k[:2] for k in flows}), missing=0, pending=0, unmatched=0,
                accounts=rows)


def receipt():
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    expected = {k:k+'/Proof.md' for k in WORKERS} | {'validation':'Review.md'}
    check(len(owners)==len(expected) and {x['id']:x['file'] for x in owners}==expected
          and len({x['task'] for x in owners if x['task'].strip()})==len(expected), 'owners')
    proof = set(expected.values()) | {'Owners.json', 'verify.py', 'individual/count.py', 'global/tail.py'}
    result = compute()
    result['evidence_sha256'] = {k:digest(HERE/k) for k in sorted(proof)}
    review = (HERE / 'Review.md').read_text(encoding='utf-8')
    for row in result['accounts']:
        feed = {'kucoin': 'KuCoin', 'binance': 'Binance'}[row['feed']]
        cost = 'Extra' if row['extra_micro_usd_per_side'] else 'Base'
        line = (f"| {feed} | {row['hours']} | {cost} | {row['sales']} | ${D(row['net_usd']):.4f} | "
                f"{row['own_count']:,} | {row['own_pct']} | {row['family_count']:,} | {row['family_pct']} |")
        check(review.count(line) == 1, f'published table mismatch {feed} {cost} {row["hours"]}')
    return result


def verify():
    result = receipt()
    check(result == json.loads((HERE / 'Result.json').read_bytes()), 'result or evidence changed')
    print('PIP-443 checked 12 histories, 16 shared months, 65,536 masks, 6 controls and 13 contributors.')


if __name__ == '__main__':
    verify()
