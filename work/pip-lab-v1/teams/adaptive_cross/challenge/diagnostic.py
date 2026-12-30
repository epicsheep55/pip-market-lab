"""PIP-254 ranking challenge. Read local derived month-end portfolios and IDs only."""
from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
import sys
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal as D, getcontext
from pathlib import Path
from statistics import median

getcontext().prec = 78
HERE = Path(__file__).resolve().parent
PAPER = ('SPY', 'QQQ', 'AI', 'Mix', 'Trend', 'Relative')
ACTUAL = ('Adaptive', 'Equal', 'Matched')
POLICIES = PAPER + ACTUAL
COSTS = ('Base', 'Stress')
DATES = tuple(f'{2020+i//12}-{1+i%12:02d}' for i in range(78))
ZERO = D(0)
ONE = D(1)
START = D(40000)
TIE = D('1e-12')
BP = D(10000)


def check(ok, name):
    if not ok:
        raise ValueError(name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def mean(values):
    values = tuple(values)
    check(values, 'empty mean')
    return sum(values, ZERO) / len(values)


def number(s):
    x = D(s)
    check(x.is_finite(), 'nonfinite')
    return x


def records(data, required):
    reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
    check(reader.fieldnames and set(required.split()) <= set(reader.fieldnames), 'columns')
    check(len(set(reader.fieldnames)) == len(reader.fieldnames), 'repeated columns')
    for row in reader:
        check(None not in row and None not in row.values(), 'row width')
        yield row


def collect(months, picks):
    series = {c:{p:[START] for p in POLICIES} for c in COSTS}
    by_cost = {c:[] for c in COSTS}
    for r in records(months, 'span mode cost policy month economic liquid change paid due'):
        if r['span'] != 'Long' or r['mode'] != 'Keep' or r['policy'] not in POLICIES:
            continue
        check(r['cost'] in COSTS, 'unrecognized cost')
        values = series[r['cost']][r['policy']]
        check(len(values) <= len(DATES) and r['month'] == DATES[len(values)-1], 'missing, duplicate or unordered balance')
        value = number(r['economic'])
        check(value > 0 and value == number(r['liquid']), 'net balance')
        check(number(r['paid']) == number(r['due']) == ZERO, 'Keep payment')
        check(abs(value - values[-1] - number(r['change'])) < D('1e-38'), 'change reconciliation')
        values.append(value)
    for r in records(picks, 'cost month first second ' + ' '.join(PAPER)):
        check(r['cost'] in COSTS, 'unrecognized signal cost')
        rows = by_cost[r['cost']]
        check(len(rows) < len(DATES) and r['month'] == DATES[len(rows)], 'missing, duplicate or unordered picks')
        rows.append(r)
    for cost in COSTS:
        check(len(by_cost[cost]) == 78 and all(len(v) == 79 for v in series[cost].values()), 'incomplete series')
    return series, by_cost


@dataclass(frozen=True)
class Decision:
    month: str
    eligible: tuple[str, ...]
    picked: tuple[str, ...]
    returns: dict[str, D]
    metrics: dict[str, D]


def score_month(i, values, signal):
    if i < 6:
        check(signal['first'] == signal['second'] == 'Equal', 'warmup')
        check(all(signal[p] == '' for p in PAPER), 'premature score')
        return None
    # Each series starts at index 0 with capital and month i closes at index i+1.
    scores = {p:(values[p][i] - values[p][i-6]) / values[p][i-6] for p in PAPER}
    for p in PAPER:
        check(abs(scores[p] - number(signal[p])) < D('1e-46'), 'prior score ' + p + ' ' + DATES[i])
    eligible = tuple(sorted((p for p in PAPER if scores[p] > 0), key=lambda p:-scores[p]))
    chosen = eligible[:2]
    check((signal['first'], signal['second']) == chosen + ('Cash',)*(2-len(chosen)), 'wrong picks ' + DATES[i])
    r = {p:values[p][i+1] / values[p][i] - ONE for p in POLICIES}
    d = D(len(chosen)) / 2
    s = sum((r[p] for p in chosen), ZERO) / 2
    e = d * mean(r[p] for p in eligible) if eligible else ZERO
    u = mean(r[p] for p in PAPER)
    c = d * u
    a, h, m = (r[p] for p in ACTUAL)
    metrics = dict(chosen=s, positive=e, matched_paper=c, equal_paper=u,
                   ranking=s-e, eligibility=e-c, chosen_vs_matched=s-c, idle=c-u,
                   residual=(a-s)-(h-u), actual_vs_equal=a-h, actual_vs_matched=a-m,
                   matched_vs_equal=m-h, ranking_implementation=(a-m)-(s-c),
                   idle_implementation=(m-h)-(c-u))
    for names in [('ranking', 'eligibility', 'idle', 'residual'),
                  ('actual_vs_matched', 'matched_vs_equal'),
                  ('chosen_vs_matched', 'idle', 'ranking_implementation', 'idle_implementation')]:
        check(abs(sum(metrics[n] for n in names) - (a-h)) < D('1e-64'), 'attribution identity')
    return Decision(DATES[i], eligible, chosen, r, metrics)


def bps(value):
    return round(float(value*BP), 6)


def identity_shifts(rows):
    """Every possible pair of cyclic offsets, stratified on half-slot count."""
    arrays = []
    theoretical = ZERO
    for k in (1, 2):
        group = [x for x in rows if len(x.picked) == k]
        n = len(group)
        if n == 0:
            arrays.append([ZERO])
            continue
        frequencies = Counter(p for x in group for p in x.picked)
        theoretical += sum(frequencies[p]*sum(x.returns[p] for x in group)/(2*n) for p in PAPER)
        totals = []
        for shift in range(n):
            shifted = [group[(i+shift) % n].picked for i in range(n)]
            check(Counter(p for picks in shifted for p in picks) == frequencies, 'rotation counts')
            totals.append(sum(sum(x.returns[p] for p in labels) / 2
                              for x, labels in zip(group, shifted, strict=True)))
        arrays.append(totals)
    outcomes = [(one+two)/len(rows) for one,two in itertools.product(*arrays)]
    original = outcomes[0]
    check(abs(original-mean(x.metrics['chosen'] for x in rows)) < D('1e-64'), 'identity rotation')
    check(abs(theoretical/len(rows)-mean(outcomes)) < D('1e-64'), 'frequency expectation')
    return dict(count=len(outcomes), better=sum(x-original>TIE for x in outcomes),
                tied=sum(abs(x-original)<=TIE for x in outcomes),
                worse=sum(x-original < -TIE for x in outcomes),
                original_bp=bps(original), mean_bp=bps(mean(outcomes)), median_bp=bps(median(outcomes)),
                min_bp=bps(min(outcomes)), max_bp=bps(max(outcomes)),
                timing_bp=bps(original-mean(outcomes))), original-mean(outcomes)


def summarize(rows, series, left, right):
    check(len(rows) == right-left and rows[0].month == DATES[left] and rows[-1].month == DATES[right-1],
          'window boundaries')
    cumulative = {p:series[p][right]/series[p][left]-ONE for p in ACTUAL}
    freq = Counter(p for x in rows for p in x.picked)
    choices = [x for x in rows if len(x.eligible) > 2]
    slots = [sum(len(x.picked)==k for x in rows) for k in range(3)]
    check(sum(slots) == len(rows) and sum(freq.values()) == slots[1]+2*slots[2], 'slot counts')
    averages = {k:mean(x.metrics[k] for x in rows) for k in rows[0].metrics}
    rotation, timing = identity_shifts(rows)
    def detail(x):
        return dict(month=x.month, picked=x.picked, eligible=x.eligible,
                    paper_bp={p:bps(x.returns[p]) for p in PAPER},
                    ranking_bp=bps(x.metrics['ranking']), chosen_bp=bps(x.metrics['chosen']),
                    positive_bp=bps(x.metrics['positive']), actual_vs_equal_bp=bps(x.metrics['actual_vs_equal']))
    best = max(choices, key=lambda x:x.metrics['ranking']) if choices else None
    worst = min(choices, key=lambda x:x.metrics['ranking']) if choices else None
    without = mean(x.metrics['ranking'] for x in rows if x is not best) if best else None
    success = bool(choices and averages['ranking']>0 and without>0 and timing>0 and
                   averages['chosen_vs_matched']>0 and cumulative['Adaptive']>cumulative['Equal'])
    return dict(start=rows[0].month, end=rows[-1].month, n=len(rows),
                actual_returns_pct={p:round(float(x*100),6) for p,x in cumulative.items()},
                slots_0_1_2=slots, selections={p:freq[p] for p in PAPER},
                choices=len(choices), wins=sum(x.metrics['ranking']>TIE for x in choices),
                losses=sum(x.metrics['ranking'] < -TIE for x in choices),
                ties=sum(abs(x.metrics['ranking'])<=TIE for x in choices),
                mean_bp={p:bps(x) for p,x in averages.items()},
                best=detail(best) if best else None, worst=detail(worst) if worst else None,
                without_best_bp=bps(without) if best else None,
                rotations=rotation, requirements_met=success)


def calculate(months, picks):
    series, choices = collect(months, picks)
    summaries = {}
    csvdata = io.StringIO(newline='')
    writer = csv.writer(csvdata, lineterminator='\n')
    for cost in COSTS:
        values = series[cost]
        rows = [x for i,s in enumerate(choices[cost]) if (x:=score_month(i, values, s)) is not None]
        if cost == COSTS[0]:
            writer.writerow(['cost','month','eligible','picked'] + [n+'_bp' for n in rows[0].metrics])
        for x in rows:
            writer.writerow([cost,x.month,' '.join(x.eligible),' '.join(x.picked)] +
                            [format(y*BP,'.12f') for y in x.metrics.values()])
        summaries[cost] = {}
        for period,left,right in (('All',6,78), ('Early',6,48), ('Late',48,78)):
            summaries[cost][period] = summarize(rows[left-6:right-6], values, left, right)
    summaries['supported'] = all(summaries[c][w]['requirements_met'] for c in COSTS for w in ('Early','Late'))
    return summaries, csvdata.getvalue().encode('ascii')


def main():
    check(sys.version_info[:2] == (3,12), 'use Python 3.12')
    freeze = json.loads((HERE/'Freeze.json').read_text())
    check(sha((HERE/'Plan.md').read_bytes()) == freeze['plan_sha256'], 'changed plan')
    lock = json.loads((HERE/'Methods.json').read_text())
    for name, digest in lock['files'].items():
        check(sha((HERE/name).read_bytes()) == digest, 'changed method '+name)
    inputs = {name:(HERE.parent/name).read_bytes() for name in ('Months.csv','Picks.csv')}
    summaries, table = calculate(inputs['Months.csv'], inputs['Picks.csv'])
    summaries['inputs'] = {k:sha(v) for k,v in inputs.items()}
    summaries['methods'] = sha((HERE/'Methods.json').read_bytes())
    summaries['monthly_sha256'] = sha(table)
    for name, data in [('Attribution.csv',table),
                       ('Results.json',(json.dumps(summaries,indent=2)+'\n').encode('utf-8'))]:
        file = HERE/name
        if file.exists():
            check(file.read_bytes()==data, 'changed outputs '+name)
        else:
            file.write_bytes(data)
    print('reconciled 144 scored decisions and 12 warm-up decisions')
    print('ranking supported under protocol', summaries['supported'])


if __name__ == '__main__':
    main()
