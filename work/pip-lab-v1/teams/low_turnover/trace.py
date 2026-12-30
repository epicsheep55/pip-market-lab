"""Post-score accounting diagnostic. No further rules or counterfactual prices."""
from collections import defaultdict
import csv
from datetime import UTC, datetime
import json
from freeze import HERE, digest, require, verify


def select(table):
    with (HERE/(table+'.csv')).open(newline='', encoding='ascii') as fp:
        for r in csv.DictReader(fp):
            if (r['rule'] in ('fixed','reset') and r['window'] == 'full'
                    and r['scenario'] == 'standard' and not r['omitted']):
                yield r


def group_summary(rows):
    raw = sum(int(r['raw']) for r in rows)
    friction = sum(int(r['friction']) for r in rows)
    net = sum(int(r['net']) for r in rows)
    require(raw-friction == net, 'bucket cash')
    best = max(rows, key=lambda r: int(r['net']), default=None)
    top = None
    if best:
        top = dict(symbol=best['symbol'], net=int(best['net']),
                   decision=datetime.fromtimestamp(int(best['decision']),UTC).isoformat())
    return dict(count=len(rows), raw=raw, friction=friction, net=net, top=top,
                zec_net=sum(int(r['net']) for r in rows if r['symbol']=='ZECUSDT'))


def trace(group, cases, ledgers):
    # Exactly these accounts had no missed entries or smaller-than-minimum rejections.
    for rule in ('fixed','reset'):
        record = cases[group,rule]
        require(record['net'] and record['missed_entry'] == record['too_small'] == '0',
                'unexplained missing action')
    f, r = ledgers[group,'fixed'], ledgers[group,'reset']
    common = f.keys() & r.keys()
    blocked, busy = [], []
    for key, trade in f.items():
        if key in common:
            require(trade == {**r[key], 'rule':'fixed', 'cash':trade['cash']},
                    'matched sale differs in more than balance')
            continue
        t = int(trade['decision'])
        occupied = any(int(row['entry']) <= t <= int(row['exit']) for row in r.values())
        (busy if occupied else blocked).append(trade)
    new = [v for k,v in r.items() if k not in common]
    shared = [f[k] for k in sorted(common)]
    buckets = {'same_decision':group_summary(shared), 'fixed_when_blocked':group_summary(blocked),
               'fixed_when_busy':group_summary(busy), 'only_reset':group_summary(new)}
    orig, filtered = (int(cases[group,rule]['net']) for rule in ('fixed','reset'))
    require(len(shared)+len(busy)+len(blocked) == len(f) and len(shared)+len(new) == len(r), 'counts')
    require(buckets['same_decision']['net']+buckets['only_reset']['net'] == filtered, 'reset cash')
    require(buckets['same_decision']['net']+buckets['fixed_when_blocked']['net']
            +buckets['fixed_when_busy']['net'] == orig, 'fixed cash')
    buckets['fixed_less_reset'] = orig-filtered
    buckets['fixed_less_reset_excluding_zec_rows'] = (orig-filtered
        -buckets['fixed_when_blocked']['zec_net']-buckets['fixed_when_busy']['zec_net']
        +buckets['only_reset']['zec_net'])
    return buckets


def main():
    receipt = json.loads((HERE/'receipt.json').read_text())['sealed']
    for file in ('trades.csv','cases.csv'):
        require(digest(HERE/file) == receipt['files'][file]['sha256'], file)
    cases = {(r['group'],r['rule']):r for r in select('cases')}
    ledgers = defaultdict(dict)
    for row in select('trades'):
        book = ledgers[row['group'],row['rule']]
        key = (row['decision'],row['symbol'])
        require(key not in book, 'duplicate')
        book[key] = row
    result = {group:trace(group,cases,ledgers) for group in ('majors','solana')}
    result.update(stage='post-score accounting only', source=digest(HERE/'receipt.json'),
                  code=digest(HERE/'trace.py'))
    verify('trace.json', result, create=True)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
