"""Run with Python 3.12 -B -I -S. Synthetic diagnostics only."""
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
from itertools import product
from pathlib import Path
import decimal
import json
import math
import sys

HERE = Path(__file__).resolve().parent
FROZEN = HERE / 'Seal.json'
REFERENCE = HERE / 'ceiling.py'
LEAD = HERE.parents[1] / 'ceiling.py'
RECEIPT = HERE / 'Agreement.json'
CASH = Fraction(40000)
GOAL = Fraction(88000)
LOW, HIGH = math.ulp(0.0), sys.float_info.max


def require(test, message):
    if not test:
        raise ValueError(message)


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def pinned():
    return {f: sha(HERE / f) for f in ['Plan.md', 'ceiling.py', 'challenge.py']}


def import_file(p):
    spec = spec_from_file_location('bound_check', p)
    instance = module_from_spec(spec)
    spec.loader.exec_module(instance)
    return instance


def record(p, data):
    content = dict(data, utc=datetime.now(timezone.utc).isoformat())
    with p.open('xb') as f:
        f.write((json.dumps(content, sort_keys=True, indent=2)+'\n').encode('ascii'))
    print(p.name, sha(p))


def all_choices(prices):
    # Keep every possible branch. No greedy selection or state compression.
    values = [CASH]
    for start, end in zip(prices, prices[1:]):
        factor = Fraction(end) / Fraction(start)
        values = values + [v * factor for v in values]
    require(len(values) == 4096, 'branch count')
    return max(values)


def ladders():
    for mask in product((-1, 1), repeat=12):
        path = [1.0]
        for sign in mask:
            path.append(math.ldexp(path[-1], sign))
        yield tuple(path), CASH * (2 ** mask.count(1))


def selected():
    for last in (math.nextafter(22.0, 0.0), 22.0, math.nextafter(22.0, math.inf)):
        yield (10.0,) * 12 + (last,)
    yield (10.0, 11.0, 5.0, 10.0) + (10.0,) * 9
    yield (5.0,) * 13
    yield tuple(float(x) for x in range(14, 1, -1))
    yield (LOW, HIGH) + (HIGH,) * 11
    yield (HIGH, LOW) + (LOW,) * 11
    yield tuple(map(float, (10, 11, 12, 7, 9, 9, 12, 13, 9, 7, 6, 5, 11)))
    yield (1.0, math.nextafter(1.0, math.inf)) * 6 + (1.0,)
    yield (HIGH,) * 13
    yield (LOW,) * 13
    for i in range(13):
        yield (8.0,) * i + (18.0,) + (8.0,) * (12-i)


def malformed():
    class Quotes(tuple):
        pass
    class Price(float):
        pass
    for obj in (None, (), 13, '1'*13, {'SPY': (1.0,) * 13}, [1.0]*13,
                Quotes((1.0,)*13), (1.0,)*12):
        yield obj, 'both'
    yield (1.0,)*14, 'single'
    for n in (13, 17):
        for idx in range(n):
            for bad in (0.0, -0.0, -1.0, -LOW, math.inf, -math.inf, math.nan, None, True,
                        False, 1, '1', Price(1), decimal.Decimal(1), Fraction(1), 1+0j):
                yield (1.0,) * idx + (bad,) + (1.0,) * (n-idx-1), 'both'


def exercise(implementations):
    counts = Counter()
    seq_digest = sha256()
    totals = Counter()

    def compare(prices, target, label):
        counts[label] += 1
        seq_digest.update(repr((prices, target)).encode('ascii'))
        totals['below' if target < GOAL else 'exact' if target == GOAL else 'above'] += 1
        for impl in implementations:
            v = impl.upper_bound(prices)
            require(type(v) is Fraction and v == target, ('single', label, counts[label]))
            roll = impl.rolling(prices)
            require(type(roll) is tuple and roll == (v,) and type(roll[0]) is Fraction,
                    ('singleton rolling', counts[label]))

    for seq, expected in ladders():
        compare(seq, expected, 'ladders')
    for idx, seq in enumerate(selected()):
        expected = all_choices(seq)
        if idx < 4:
            require((expected < GOAL, expected == GOAL, expected > GOAL)[(0, 1, 2, 1)[idx]],
                    'boundary example')
        compare(seq, expected, 'all_choices')
    for path in (tuple(float((k*k*7 + k + 9) % 31 + 1) for k in range(36)),
                 (10.0,)*13 + (22.0,) + (10.0,)*13,
                 (LOW,)+(HIGH,)*12+(LOW,)):
        targets = tuple(all_choices(path[k:k+13]) for k in range(len(path)-12))
        counts['rolling_windows'] += len(targets)
        seq_digest.update(repr((path, targets)).encode('ascii'))
        for impl in implementations:
            values = impl.rolling(path)
            require(type(values) is tuple and values == targets and
                    all(type(v) is Fraction for v in values), 'rolling')
    for seq, mode in malformed():
        counts['bad_single'] += 1
        if mode == 'both':
            counts['bad_rolling'] += 1
        for impl in implementations:
            checks = (impl.upper_bound, impl.rolling) if mode == 'both' else (impl.upper_bound,)
            for f in checks:
                try:
                    f(seq)
                except ValueError:
                    continue
                raise ValueError(('invalid accepted', counts['bad_single']))
    return dict(counts=dict(counts), synthetic_single_years=dict(totals),
                enumerated_allocation_paths=(counts['all_choices'] + counts['rolling_windows']) * 4096,
                expected_sha256=seq_digest.hexdigest())


def main(action):
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.no_site and
            sys.flags.isolated, 'use python 3.12 -B -I -S')
    before = pinned()
    if action in ('check', 'seal'):
        outcome = exercise([import_file(REFERENCE)])
        require(pinned() == before, 'changed reviewer files')
        if action == 'seal':
            record(FROZEN, dict(method=before, synthetic=outcome))
    else:
        require(action in ('match', 'repeat'), 'unknown step')
        pin = json.loads(FROZEN.read_bytes())
        require(pin['method'] == before, 'frozen source changed')
        first = sha(LEAD)
        outcome = exercise([import_file(REFERENCE), import_file(LEAD)])
        require(outcome == pin['synthetic'], 'changed output')
        require(pinned() == before and sha(LEAD) == first, 'changed files')
        result = dict(method=sha(FROZEN), lead=first, synthetic=outcome, differences=0)
        if action == 'match':
            record(RECEIPT, result)
        else:
            prior = json.loads(RECEIPT.read_bytes())
            prior.pop('utc')
            require(prior == result, 'record drift')
    print(json.dumps(outcome, sort_keys=True))


if __name__ == '__main__':
    main(*sys.argv[1:])
