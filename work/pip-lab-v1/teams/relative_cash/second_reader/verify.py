"""Independent-to-primary reconciliation based on the sealed reconstruction."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import HERE, OLD, ORIGINAL, SOURCE, check, pinned, runtime, save, sha

RUN = '92085ffe9a6845a553d225ca16f6a65985d2dcd6b6d2733ccc1f40ace591e271'
LEAD = 'ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb'
ROOT = HERE.parent
ORIG = ('Keep', 'Hold', 'Cash')
NEW = ('Absolute', 'Relative')
LABELS = ['window', 'cost', 'mode', 'excluded']
WINDOW = ('early', 'later')
CASES = ('standard', 'stress')
FILES = ('Sales', 'Daily', 'Decisions', 'Declined')


def independent():
    data = json.loads(pinned(HERE / 'Reconstruction.json', RUN))
    for name, mark in data['code'].items():
        pinned(HERE / name, mark)
    pinned(ROOT / 'Plan.md', data['plan'])
    source = json.loads(pinned(OLD / 'Source.json', SOURCE))
    for name, mark in source['sources'].items():
        pinned(OLD / name, mark)
    check(data['source'] == SOURCE and data['old'] == ORIGINAL)
    return data


def names(seq):
    return ' '.join(sorted(seq))


def projected(blob, rule, labels):
    # Map the independently saved records onto the primary and original file schemas.
    result = {}
    obs = blob['summary']
    reviews = blob['Decisions']
    histories = defaultdict(list)
    for w in reviews:
        for sym, entered in w['past_fifth'].items():
            histories[sym, entered].append(w['date'])
    sales = []
    for sale in blob['Sales']:
        key = (sale['ticker'], sale['entry'])
        extra = histories[key]
        amount = Fraction(sale['ratio']) * sale['price_units']
        row = dict(labels, **sale)
        row.update(entry_ticks=row.pop('price_units'), exit_ticks_num=amount.numerator,
                   exit_ticks_den=amount.denominator, first_below5=extra[0] if extra else '',
                   reviews_below5=len(extra))
        row.pop('ratio')
        sales.append(row)
    result['Sales'] = sales
    result['Daily'] = [dict(labels, **{k: v for k, v in r.items() if k not in ('intraday', 'marks')},
                            tickers=names(r['marks'])) for r in blob['Daily']]
    result['Declined'] = [dict(labels, **r) for r in blob['Declined']]
    prior = {}
    prev = set()
    for r in blob['Daily']:
        prior[r['date']] = prev
        prev = set(r['marks'])
    result['Decisions'] = []
    for w in reviews:
        d = w['date']
        rank = rule[d]['ranking']
        eligible = w['qualifies'] if w['positive'] >= 6 else []
        retained = set(w['open_after'].split()) - set(w['buys'])
        gaps = prior[d] - set(w['after_gaps'])
        filtered = set(w['after_gaps']) - retained
        check(set(w['sold']) == (gaps | filtered))
        reasons = w['blocked']
        key = lambda label: ' '.join(s for s in rank[:3] if reasons.get(s) == label)
        requests = ' '.join(s for s in eligible if reasons.get(s) in (None, 'funding'))
        result['Decisions'].append(dict(**labels, date=d, known_close=w['known_close'],
            positive=w['positive'], top3=w['top3'], open_after=w['open_after'], prior_close=rule[d]['baseline'],
            mean=rule[d]['mean'], ranked=' '.join(rank), eligible=' '.join(eligible), before=names(prior[d]),
            opening_stops=names(gaps), rule_sales=names(filtered), retained=names(retained),
            below_five=names(w['past_fifth']), already=key('existing'), full=key('filled'), sold_today=key('sold'),
            requests=requests, bought=' '.join(w['buys']), denied=key('funding')))
    sums = {k:v for k,v in obs.items() if k not in {
        'credits','distinct','distinct_retained','draw_at_pct','gaps','qualified',
        'retained_lot_weeks','retained_weeks','same_day'}}
    assets = obs['per_asset']
    dates = sorted({r['date'] for r in blob['Declined']})
    sums.update(best=sales[obs['best']['sequence']-1] if obs['best'] else None,
                top_asset=max(sorted(assets), key=assets.get, default=None),
                reasons=Counter(r['reason'] for r in sales), count_by_asset=Counter(r['ticker'] for r in sales),
                total_debits=sum(r['reserve'] for r in blob['purchases']), total_credits=obs['credits'],
                breadth_weeks=sum(w['positive'] >= 6 for w in reviews), ceiling_slots=len(reviews)*3,
                ceiling_names=obs['qualified'], decisions_below5=obs['retained_weeks'],
                retained_below5=obs['retained_lot_weeks'], extended_lots=obs['distinct_retained'],
                first_denial=dates[0] if dates else None, denial_dates=len(dates), same_day_sales=obs['same_day'])
    result['Accounts'] = [sums]
    return result


def project_all(data):
    return {(w, c, m, ''): projected(data[w][c][m], data[w]['signals'],
                                  dict(window=w, cost=c, mode=m, excluded=''))
            for w in WINDOW for c in CASES for m in ORIG + NEW}


def same(summary, actual, old, location):
    if old:
        summary = {k: summary[k] for k in actual}
        if summary['best']:
            summary['best'] = {k: summary['best'][k] for k in actual['best']}
    check(summary == actual, (location, {k: (summary.get(k), actual.get(k)) for k in set(actual) | set(summary)
                                        if summary.get(k) != actual.get(k)}, set(actual) ^ set(summary)))


def compare(records, data, old):
    counts = Counter()
    policies = ORIG if old else ORIG + NEW
    for file in ('Accounts', *FILES):
        src = data[file]
        if file == 'Accounts':
            rows = json.loads(src)
        else:
            rows = csv.DictReader(io.StringIO(src.decode('utf8')))
        by_id = defaultdict(list)
        for row in rows:
            if old and (row['mode'] not in ORIG or row['excluded']):
                continue
            identity = tuple(row[k] for k in LABELS)
            check(identity in records and row['mode'] in policies, identity)
            by_id[identity].append(row)
        for key, detail in records.items():
            if key[2] not in policies:
                continue
            for i, (calculated, observed) in enumerate(zip(detail[file], by_id[key], strict=True)):
                counts[file] += 1
                if file == 'Accounts':
                    same(calculated, observed, old, key)
                else:
                    expected = {k: str(v) for k, v in calculated.items() if not old or k in observed}
                    check(expected == observed, (file, key, i, expected, observed))
    return counts


def original(records):
    proofs = json.loads(pinned(OLD / 'Computed.json', ORIGINAL))
    old = {Path(name).stem: pinned(OLD / name, pin) for name, pin in proofs.items()}
    return compare(records, old, True)


def stress(book, costlier):
    def key(row):
        return row['entry'], row['ticker'], row['exit'], row['ratio']
    std = book['summary']['net']
    hi = costlier['summary']['net']
    fixed = sum((620000 * Fraction(s['ratio']) * Fraction(199, 200)**2) // 1 - 632400
                for s in book['Sales'])
    return dict(standard_net=std, stress_net=hi, stress_fixed_history=fixed,
                rate_effect=fixed-std, funding_path_effect=hi-fixed,
                unchanged_sales=list(map(key, book['Sales'])) == list(map(key, costlier['Sales'])))


def reconcile_pairs(rows, w, c, m, portfolio):
    def index(tag):
        return {(r['ticker'], r['entry']): r for r in portfolio[tag]['Sales']}
    new = index(m)
    old = index('Keep')
    buckets = {tag: dict(better=0, delta=0, entries=0)
               for tag in ['candidate_only', 'earlier', 'keep_only', 'later', 'same_date']}
    for ticker, entry in sorted(set(new) | set(old)):
        candidate = new.get((ticker, entry), {})
        keep = old.get((ticker, entry), {})
        a, b = candidate.get('exit', ''), keep.get('exit', '')
        category = 'same_date' if a == b else 'earlier' if a < b else 'later'
        if not a or not b:
            category = 'keep_only' if not a else 'candidate_only'
        v = candidate.get('net', 0) - keep.get('net', 0)
        expected = dict(window=w, cost=c, mode=m, ticker=ticker, entry=entry, group=category,
                        candidate_exit=a, keep_exit=b, candidate_net=str(candidate.get('net', '')),
                        keep_net=str(keep.get('net', '')), delta=str(v))
        observed = rows.pop((w, c, m, ticker, entry))
        check(observed == expected, (observed, expected))
        buckets[category]['entries'] += 1
        buckets[category]['delta'] += v
        buckets[category]['better'] += int(v > 0)
    sealed_pairs = portfolio[m]['contrast']
    for cat, values in buckets.items():
        tag = {'candidate_only': 'variant_only', 'same_date': 'same'}.get(cat, cat)
        check(sealed_pairs['counts'].get(tag, 0) == values['entries'])
        check(sealed_pairs['net_delta'].get(tag, 0) == values['delta'])
    return buckets


def comparisons(data, files, old_counts):
    results = json.loads(files['Comparisons'])
    paired = {}
    for row in csv.DictReader(io.StringIO(files['Paired'].decode())):
        k = tuple(row[x] for x in ('window', 'cost', 'mode', 'ticker', 'entry'))
        check(k not in paired)
        paired[k] = row
    n = len(paired)
    test = {}
    charges = {}
    verdict = {tag: True for tag in NEW}
    for w in WINDOW:
        for m in ['Keep', *NEW]:
            charges[w+'/'+m] = stress(data[w]['standard'][m], data[w]['stress'][m])
        for c in CASES:
            for m in NEW:
                portfolio = data[w][c]
                summary = portfolio[m]['summary']
                others = ['Keep', 'Hold', 'Cash'] + (['Absolute'] if m == 'Relative' else [])
                differences = {k: summary['net'] - portfolio[k]['summary']['net'] for k in others}
                failed = [k for k, diff in differences.items() if diff <= 0]
                failed += [k for k in ('without_best', 'without_asset') if summary[k] <= 0]
                if summary['missing']:
                    failed.append('missing')
                if summary['sales'] < 100:
                    failed.append('sales')
                if failed:
                    verdict[m] = False
                key = '/'.join((w, c, m))
                test[key] = dict(differences=differences, failed=failed,
                                 paired_with_keep=reconcile_pairs(paired, w, c, m, portfolio))
    check(not paired)
    dates = {signal[k] for signal in data['later']['signals'].values() for k in ('known_close','baseline')}
    prior = sorted(x for x in dates if x < '2024-01-01')
    old = {k+('.json' if k == 'Accounts' else '.csv'): v for k, v in old_counts.items()}
    predicted = dict(original_control_matches=old, passes=verdict, reused_earlier_prices=prior,
                     stress=charges, tests=test)
    check(predicted == results, {k: (v, results.get(k)) for k, v in predicted.items() if results.get(k) != v})
    return n, predicted


def run():
    runtime()
    data = independent()
    index = project_all(data)
    old_counts = original(index)
    computed = json.loads(pinned(ROOT / 'Computed.json', LEAD))
    freeze = json.loads(pinned(ROOT / 'Freeze.json', computed['freeze']))
    check(freeze['source'] == SOURCE and freeze['plan'] == data['plan'] and freeze['controls'] == ORIGINAL)
    pinned(ROOT / 'replay.py', freeze['method'])
    files = {Path(n).stem: pinned(ROOT / n, key) for n, key in computed['files'].items()}
    main_counts = compare(index, files, False)
    pairs, record = comparisons(data, files, old_counts)
    output = dict(independent=RUN, primary=LEAD, method=sha(Path(__file__).read_bytes()),
                  matched_primary=main_counts, matched_original=old_counts, matched_pairs=pairs,
                  comparisons=record)
    print('PIP-173', old_counts)
    print('PIP-182', main_counts, 'paired', pairs, 'qualified', record['passes'])
    print('Matched', save('Match.json', output))


if __name__ == '__main__':
    run()
