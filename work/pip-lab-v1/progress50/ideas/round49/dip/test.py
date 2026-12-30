"""Adversarial timing and direction checks. Read only frozen code and prior clock metadata."""
from decimal import Decimal as D
from hashlib import sha256
import csv
import json
from math import gcd
from pathlib import Path
import runpy
import sys

assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert __debug__ and sys.version_info[:2] == (3,12)
IDEAS = Path(__file__).resolve().parents[2]
PINS = {
    'round49/Plan.md':'68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64',
    'round49/breadth/gate.py':'7d498f1046a2250b2bf8205e61bbec36d5146fc05f40eef95cbcf963dbfa244b',
    'round49/breadth/prepare.py':'f1bf4bb5837532e274f89b3ccc4964f3c4f8dcd2fd4c086d0d7e49c69c5ea3e8',
    'round47/breadth/Freeze.json':'fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf',
    'round41/breadth/prepare.py':'eb9aac4653d1110885053bb2a294966b5067302757f4e87eadf06cf134d0d857',
    'round37/breadth/prepare.py':'3b515a30dca7f228a1d19731e4e1dea599b077278b920a669d2421f92ceaf58e',
    'round47/dip/Timing.json':'e6ee0d1d7c04074484c2348dfedc22923dbe0011ecd23c6fb6e7efedd604d9e0',
}
for path,pin in PINS.items():
    f = IDEAS/path
    assert f.resolve() == f and f.is_relative_to(IDEAS) and sha256(f.read_bytes()).hexdigest() == pin, path
gate = runpy.run_path(str(IDEAS/'round49/breadth/gate.py'))
clock = runpy.run_path(str(IDEAS/'round37/breadth/prepare.py'))
prior = json.loads((IDEAS/'round47/dip/Timing.json').read_bytes())['timing']
syms = tuple('BNB BTC ETH SOL TAO XRP ZEC'.split())
assert syms == gate['SYMS']
evaluate = gate['evaluate']
windows = clock['windows']
consume = clock['consume']


def fixture(changes):
    # Add the supplied seven signed changes at their ending hour, D-relative.
    out = {}
    for j,s in enumerate(syms):
        x = D(100)
        seq = []
        for h in range(-168,0):
            if h in changes:
                x += changes[h][j]
            seq.append(x)
        out[s] = tuple(seq)
    return out


def oracle(book):
    # Independent nonnegative count arithmetic; no division or rounded comparisons.
    transitions = list(zip(*[tuple((b>a)-(b<a) for a,b in zip(seq[-25:-1],seq[-24:],strict=True))
                              for seq in (book[s] for s in syms)], strict=True))
    assert len(transitions) == 24
    rising = sum(book[s][-1] > book[s][-25] for s in syms)
    out = {'rising':rising}
    best = None
    ties = []
    for i,s in enumerate(syms):
        weak = [row[:i].count(-1)+row[i+1:].count(-1) >= 4 for row in transitions]
        gains = [row[i] == 1 for row in transitions]
        w = sum(weak)
        a = sum(g and bad for g,bad in zip(gains,weak,strict=True))
        b = sum(gains)-a
        out[s] = f'{w}/{a}/{b}'
        if w in (0,24):
            continue
        num, den = a*24 - (a+b)*w, w*(24-w)
        if best is None or num*best[1] > den*best[0]:
            best, ties = (num,den), [s]
        elif num*best[1] == den*best[0]:
            ties.append(s)
    maximum = ''
    if best is not None:
        divisor = gcd(*best)
        maximum = f'{best[0]//divisor}/{best[1]//divisor}'
    winner = ties[0] if rising >= 4 and len(ties) == 1 and best[0] > 0 else ''
    return dict(out, maximum=maximum, ties=len(ties), winner=winner)


def challenge():
    cases = []
    def check(label, value):
        assert value, label
        cases.append(label)
    def refuse(label, fn):
        try:
            fn()
        except ValueError:
            cases.append(label)
        else:
            raise AssertionError(label)
    def run(changes):
        panel = fixture(changes)
        result = evaluate(panel)
        assert result == oracle(panel), (changes,result)
        return result
    hit = (1,-1,-1,-1,-1,0,0)
    up = (0,2,2,2,2,0,0)
    first = run({-24:hit,-1:up})
    last = run({-24:up,-1:hit})
    check('first and last transitions each count',first == last and first['BNB'] == '1/1/0' and first['maximum'] == '1/1')
    check('a fourth fall cannot qualify itself',first['BTC'] == '0/0/1')
    check('flat peer contributes no rise', first['ZEC'] == '1/0/0')
    check('daily loser can win',run({-24:hit,-1:(-2,*up[1:])})['winner'] == 'BNB')
    tie = run({-24:(*hit[:-1],1), -1:up})
    check('two equal positive maxima abstain',tie['winner'] == '' and tie['ties'] == 2)
    check('weak breadth retains diagnostics',run({-24:hit})['maximum'] == '1/1' and not run({-24:hit})['winner'])
    zero = run({-24:(0,*hit[1:]),-1:up})
    check('zero maximum retains three ties', (zero['maximum'],zero['ties'],zero['winner']) == ('0/1',3,''))
    negative = run({-24:(0,*hit[1:]),-1:(2,)*7})
    check('negative maximum has reduced fraction',negative['maximum'] == '-1/23' and not negative['winner'])
    check('zero weak hours excluded',run({-1:up})['ties'] == 0)
    all_down = run({t:(-1,)*7 for t in range(-24,0)})
    check('24 weak hours excluded',all_down['BNB'] == '24/0/0' and all_down['maximum'] == '')
    gap = run({-24:hit,-23:up,-22:(1,)*7,-21:(1,)*7,-20:(1,)*7,-1:(0,*hit[1:])})
    check('both denominators and all 24 transitions',gap['BNB'] == '2/1/3' and gap['maximum'] == '4/11')
    check('earlier comparison excluded',run({-25:(1,)*7,-24:hit,-1:up}) == first)
    sample = fixture({-24:hit,-1:up})
    for key,v in [('zero',D(0)), ('negative',D(-1)), ('nonfinite',D('NaN')), ('nondecimal',100)]:
        bad = dict(sample, ZEC=(v,)+sample['ZEC'][1:])
        refuse(key+' in unused warmup',lambda:evaluate(bad))
    refuse('missing symbol',lambda:evaluate({s:v for s,v in sample.items() if s != 'TAO'}))
    refuse('167 closes',lambda:evaluate(dict(sample,SOL=sample['SOL'][1:])))
    refuse('169 closes',lambda:evaluate(dict(sample,SOL=sample['SOL']+(D(1),))))
    refuse('prestart warmup underflow',lambda:windows(sample,167))
    refuse('insufficient at offset',lambda:windows(sample,169))
    bars = [('BNB',t,(D(1),D(2),D(1),D(1))) for t in range(168)]
    for label, bad in [('missing',bars[:-1]),('duplicate',bars[:2]+bars[1:]),
                       ('misordered',bars[1:]+bars[:1]),('trailing',bars+bars[:1])]:
        refuse('reader rejects '+label,lambda:consume(bad,('BNB',),range(168)))
    # All synthetic, including future extremes. No current close or opening in a valid slice.
    extended = {s:(D('9'),)+sample[s]+(D('1e30'),D('1e-30')) for s in syms}
    check('earlier and future mutations do not change decision',evaluate(windows(extended,169)) == first)
    check('time order independent of symbol iteration',evaluate(dict(reversed(list(sample.items())))) == first)
    receipts = {t:(t+1)*clock['H'] for t in range(-168,0)}
    late = {**receipts,-1:1}
    check('a late D-1 label is unavailable at D even if prior to entry',
          late.keys() == receipts.keys() and max(receipts.values()) == 0 < max(late.values()) < clock['H'])
    return cases


def grid():
    count = 0
    # Vary every transition, candidate, peer-count boundary and own direction.
    for t in range(-24,0):
        for j in range(7):
            for n_down in (3,4,5):
                for own in (-1,0,1):
                    steps = [-1]*n_down+[0]*(6-n_down)
                    steps.insert(j,own)
                    extra = -1 if t != -1 else -24
                    panel = fixture({t:steps, extra:(2,)*7})
                    actual = evaluate(panel)
                    assert actual == oracle(panel)
                    assert actual[syms[j]].split('/')[0] == str(int(n_down >= 4))
                    count += 1
    return count


def clocks():
    labels, dates, H = (clock[k] for k in ('HOURS','DATES','H'))
    class Guard:
        def __init__(self, start, end):
            self.start, self.end = start, end
        def __len__(self):
            return len(labels)
        def __getitem__(self, selector):
            assert selector == slice(self.start, self.end)
            return labels[selector]
    assert labels[-1] == dates[-1]-H and labels[0] == dates[0]-168*H
    for i,d in enumerate(dates):
        section = windows({s:Guard(i*6, i*6+168) for s in syms},(d-labels[0])//H)
        assert all(seq == range(d-168*H,d,H) for seq in section.values())
    for key,start in [('full',clock['L']),('restart',clock['R'])]:
        ds = [d for d in dates if d >= start]
        assert ds[0] == start and len(ds) == prior[key]['reviews']
        assert sum(d+25*H < clock['U'] for d in ds) == prior[key]['horizon_permits']
        assert ds[-5]+25*H < clock['U'] <= ds[-4]+25*H
    return prior


def pipeline():
    # Use only the real assembly functions. Replace every price source with synthetic
    # tagged values. No archive runner or output saver is invoked.
    prepare = runpy.run_path(str(IDEAS/'round49/breadth/prepare.py'))
    old = json.loads((IDEAS/'round47/breadth/Freeze.json').read_bytes())
    assert prepare['PREVIOUS'] == PINS['round47/breadth/Freeze.json']
    assert old['reader'] == PINS['round41/breadth/prepare.py']
    stream = runpy.run_path(str(IDEAS/'round41/breadth/prepare.py'))
    assert stream['COMMON'] == old['helpers']
    assert next(iter(stream['COMMON'])) == 'progress50/ideas/round37/breadth/prepare.py'
    assert prepare['PLAN'] == PINS['round49/Plan.md']
    dates = clock['DATES']
    labels = clock['HOURS']
    inspected = []
    def fake(feed):
        for j,s in enumerate(syms):
            for k,t in enumerate(labels):
                # Different close for every symbol/hour/feed. All other slots are poison.
                v = D(100000*(j+1)+k+feed*1000000)
                yield s,t,(None,None,None,v)
    def evaluate_spy(panel):
        feed, i = divmod(len(inspected),len(dates))
        assert feed in (0,1)
        for j,s in enumerate(syms):
            begin = 100000*(j+1) + 6*i + feed*1000000
            assert len(panel[s]) == 168 and all(c == begin+k for k,c in enumerate(panel[s]))
        inspected.append((feed,i))
        return evaluate(panel)
    outputs, report = prepare['build'](
        {**gate, 'evaluate':evaluate_spy}, clock,
        {'binance':lambda names,hours,pins: fake(1)},
        {'SYMS':syms, 'kucoin':lambda index: fake(0)}, {})
    assert len(inspected) == len(dates)*2 == 3896
    assert report['hours_per_symbol'] == len(labels)
    assert report['missing'] == report['duplicates'] == 0
    choices = csv.DictReader(outputs['Choices.csv'].decode('ascii').splitlines())
    for d,row in zip(dates,choices,strict=True):
        assert row == {'decision':clock['stamp'](d),'kucoin':'','binance':''}
    ranks = csv.DictReader(outputs['Ranks.csv'].decode('ascii').splitlines())
    for (f,i),row in zip(inspected,ranks,strict=True):
        assert row['feed'] == ('kucoin','binance')[f] and row['decision'] == clock['stamp'](dates[i])
        assert all(row[s] == '0/0/24' for s in syms)
        assert [row[k] for k in ('maximum','ties','winner','rising')] == ['', '0','','7']
    return dict(invented_feed_reviews=len(inspected), inspected_cells=len(inspected)*7*168,
                per_feed_unique_opening_labels=len(labels), schedule_rows=len(dates),
                first_label=report['first'], last_label=report['last'])


if __name__ == '__main__':
    print(json.dumps(dict(pins=PINS, timing=clocks(), synthetic=challenge(), grid=grid(),
                          pipeline=pipeline()),indent=2))
