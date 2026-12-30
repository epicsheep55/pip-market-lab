"""PIP-226. Synthetic tests, immutable method pin, and comparison."""
from pathlib import Path
from fractions import Fraction
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import decimal
import json
import math
import random
import struct
import sys


HERE = Path(__file__).resolve().parent
RULE = HERE / 'rule.py'
LEAD = HERE.parent / 'rule.py'
FILES = ('rule.py', 'Plan.md', 'challenge.py', '../../../multi_asset/Interface.md')
SEAL = HERE / 'Freeze.json'
LOW, HIGH = math.ulp(0.0), sys.float_info.max


def check(ok, *why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def method():
    return {name: digest(HERE / name) for name in FILES}


def write(path, data):
    data = dict(data, utc=datetime.now(timezone.utc).isoformat())
    with path.open('x', encoding='utf8', newline='\n') as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write('\n')
    print(path.name, digest(path))


def positive(bits):
    return struct.unpack('>d', bits.to_bytes(8, 'big'))[0]


def synth():
    yield 'flat', (1.0,) * 13
    yield 'up', tuple(map(float, range(1, 14)))
    yield 'down', tuple(map(float, range(13, 0, -1)))
    yield 'rally_then_drop', (0.5,) * 12 + (0.375,)
    yield 'rebound_below_average', (4.0,) * 11 + (0.5, 1.0)
    yield 'pullback_above_average', (0.5,) * 11 + (4.0, 1.0)
    yield 'all_low', (LOW,) * 13
    yield 'all_high', (HIGH,) * 13
    yield 'scale_span', (LOW, HIGH) * 6 + (1.0,)
    yield 'underflow', (LOW,) * 12 + (LOW * 2.0,)
    yield 'tiny_negative', (1.0,) * 3 + (1.125,) * 8 + (LOW, 1.0)
    yield 'last_above', (HIGH,) * 11 + (math.nextafter(HIGH, 0.0), HIGH)
    for base in (LOW * 8, sys.float_info.min, 1.0, 2.0 ** 600, HIGH):
        for x in (math.nextafter(base, 0.0), base, math.nextafter(base, math.inf)):
            if not math.isfinite(x):
                continue
            for j in range(13):
                yield 'one_ulp', (base,) * j + (x,) + (base,) * (12-j)
    for scale in (-1073, -930, -50, 0, 500, 1019):
        for last in (9, 10, 11):
            # The nine previous values have mean ten.
            seq = [1, 1, 1, 6, 7, 8, 9, 10, 11, 12, 13, 14, last]
            yield 'scaled', tuple(math.ldexp(float(x), scale) for x in seq)
    for head in (HIGH, LOW):
        for x in (1.25, 0.75, 1.0):
            yield 'ignored_prefix', (head,) * 3 + (1.0,) * 9 + (x,)
    rng = random.Random(226)
    for _ in range(1024):
        yield 'wide', tuple(positive(rng.randrange(1, 0x7ff0000000000000)) for _ in range(13))
        center = rng.randrange(64, 0x7fefffffffffff00)
        yield 'adjacent', tuple(positive(center + rng.randrange(-32, 33)) for _ in range(13))
        # Nine previous real numbers are pairs that cancel around the final value.
        q = rng.randrange(1000000, 2000000)
        offsets = [rng.randrange(1, q) for _ in range(4)]
        prior = [q+d for d in offsets] + [q-d for d in offsets] + [q]
        rng.shuffle(prior)
        yield 'exact_tie', tuple(map(float, [3, 4, 5] + prior + [q]))


def gaps():
    class String(str): pass
    class Tuple(tuple): pass
    class Dict(dict): pass
    class Float(float): pass
    a = (1.0,) * 13
    for bad in [None, 0, 1, 'SPY', [], (), {}, Dict(SPY=a), {'spy': a}, {'SPY': a, 'QQQ': a},
                {String('SPY'): a}, {'SPY': Tuple(a)}, {'SPY': list(a)}, {'SPY': None},
                {'SPY': a[:12]}, {'SPY': a+(1.0,)}, {'QQQ': a}]:
        yield bad
    for j in range(13):
        for x in (math.nan, math.inf, -math.inf, 0.0, -0.0, -1.0, -LOW, True, False,
                  1, None, '1', decimal.Decimal('1'), complex(1), Float(1.0)):
            yield {'SPY': a[:j]+(x,)+a[j+1:]}


def load(file):
    spec = spec_from_file_location('standalone', file)
    m = module_from_spec(spec)
    spec.loader.exec_module(m)
    check(m.SYMBOLS == ('SPY',) and m.NAME == 'S&P 500 trend', 'metadata')
    return m.weights


def exercise(files):
    engines = [load(f) for f in files]
    outputs = sha256()
    counts = Counter()
    exposure = Counter()
    for index, (kind, seq) in enumerate(synth()):
        prices = list(map(Fraction, seq[-10:]))
        delta = 9 * prices[-1] - sum(prices[:-1])
        expected = {'SPY': 10000} if delta > 0 else {}
        counts[kind] += 1
        exposure['spy' if delta > 0 else 'tie_cash' if delta == 0 else 'below_cash'] += 1
        outputs.update(struct.pack('>13d?', *seq, delta > 0))
        for f in engines:
            h = {'SPY': seq}
            actual = f(h)
            check(type(actual) is dict and actual == expected, kind, index, 'decision')
            check(all(type(k) is str and type(v) is int for k,v in actual.items()), 'weight types')
            check(h == {'SPY': seq}, 'mutation')
            actual['SPY'] = -1
            check(f(h) == expected, 'state')
    invalid = 0
    for bad in gaps():
        for f in engines:
            try:
                f(bad)
            except ValueError:
                pass
            else:
                raise ValueError(('did not reject', invalid))
        invalid += 1
    return dict(by_kind=dict(counts), outcomes=dict(exposure), valid=sum(counts.values()),
                invalid=invalid, input_decision_sha256=outputs.hexdigest())


def main(stage):
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and
          sys.flags.isolated and sys.flags.no_site, 'use Python 3.12 -B -I -S')
    before = method()
    if stage in ('check', 'seal'):
        results = exercise([RULE])
        check(before == method(), 'changed method')
        if stage == 'seal':
            write(SEAL, dict(files=before, reference=results))
    else:
        check(stage in ('match','repeat'), 'unsupported stage')
        frozen = json.loads(SEAL.read_bytes())
        check(frozen['files'] == before, 'method pin')
        pin = digest(LEAD)
        results = exercise([RULE, LEAD])
        check(results == frozen['reference'], 'challenge changed')
        check(before == method() and digest(LEAD) == pin, 'changed source')
        match = dict(reference_sha256=digest(SEAL), lead_sha256=pin, run=results,
                     compared_implementations=2, differences=0)
        out = HERE / 'Match.json'
        if stage == 'match':
            write(out, match)
        else:
            saved = json.loads(out.read_bytes())
            saved.pop('utc')
            check(saved == match, 'evidence changed')
    print(json.dumps(results,sort_keys=True))


if __name__ == '__main__':
    main(*sys.argv[1:])
