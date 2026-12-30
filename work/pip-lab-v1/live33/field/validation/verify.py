"""Offline from the lab root. Only fixed, sanitized receipts and lab checks are read."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
OP = HERE.parents[1] / 'operator'
START = 17738
RANGE = range(START, START + 12)
load = lambda name: runpy.run_path(str(HERE/name))
C = load('check.py')
require = C['require']


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'duplicate key')
    return dict(pairs)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def report():
    pins = {}
    screens, responses = {}, {}

    def receipt(name):
        path = OP/name
        require(path.stat().st_size < 4096, 'unexpected size')
        raw = path.read_bytes()
        pins[name] = sha256(raw).hexdigest()
        return json.loads(raw, object_pairs_hook=unique)

    rows, http, missing = [], [], []
    first = receipt('First.json')
    require(first['cycle'] == START, 'start')
    for cycle in RANGE:
        name = f'screens/{cycle}.json'
        if not (OP/name).is_file():
            missing.append(cycle)
            continue
        row = receipt(name)
        screens[cycle] = row
        out = C['check'](row, cycle)
        require(not rows or rows[-1]['published'] < out['published'], 'publication order')
        rows.append(out)
        if cycle == START:
            first_check = C['first_pair'](first, row)
        name = f'loopback/{cycle}.json'
        if (OP/name).is_file():
            sample = receipt(name)
            responses[cycle] = sample
            observed = C['served'](row, sample)
            http.append(observed)
            if cycle == 17742:
                initial_http = observed
                challenges = load('adverse.py')['exercise'](row, sample)
    require(read(HERE/'FirstCheck.json') == dict(first=first_check, first_http=initial_http), 'baseline')
    independent = {module:load(module)['verify']() for module in (
        'critic/check.py','critic/sizes.py','overlap/verify.py','overlap/check_interval.py')}
    independent['critic/packet.py'] = load('critic/packet.py')['verify']()
    bounds = load('overlap/final.py')['verify']()
    independent['overlap/final.py'] = {key:bounds[key] for key in (
        'screens','pairs','crossing','completed_pairs','expiry_ambiguities','timing_holds')}
    require(independent['critic/packet.py'] == len(rows) + len(http)
            and (bounds['screens'],bounds['pairs']) == (len(rows),len(http)), 'independent replay')
    totals = {k:sum(row[k] for row in rows) for k in ('candidates','matched','skipped','requested',
        'completed','failed','fresh_matched','projected','price_marks','quote_health')}
    counts = dict(Counter(row['state'] for row in rows))
    packet = HERE.parent/'dataset/Receipt.json'
    dataset = read(packet)
    require(dataset['scope'] == 'final' and dataset['cycles'] == list(RANGE)
            and dataset['sequence']['first_count'] == 1 and not missing, 'cycle range')
    common = {k:v for k,v in pins.items() if not k.startswith('loopback/')}
    require(len(common) == 13 and all(dataset['files'].get(k) == v for k,v in common.items()),
            'first receipt and screen digests')
    for key in ('candidates','matched','skipped','requested','failed','completed'):
        require(totals[key] == dataset['totals']['complete' if key == 'completed' else key], 'totals')
    require(dataset['source_schema']['observer'] == sha256((OP/'observe.py').read_bytes()).hexdigest(),
            'collector changed')
    labels = Counter()
    for row in screens.values():
        labels.update(row['label_totals'])
    links = load('joins.py')['verify'](screens, responses)
    return dict(totals=totals, states=counts, labels=dict(labels), missing=missing, rows=rows,
                http=http, joins=links, dataset_sha256=sha256(packet.read_bytes()).hexdigest(),
                challenges=challenges,
                independent=independent, receipt_hashes=pins)


if __name__ == '__main__':
    result = report()
    require(result == read(HERE/'Result.json'), 'publication packet changed')
    print(len(result['rows']), 'screens and', len(result['http']), 'saved HTTP comparisons verified')
    print(result['totals'], result['states'])
