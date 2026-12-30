"""Checks on invented values only. Loaded with runpy after verifying the seal."""
from datetime import date, timedelta
from fractions import Fraction as F
import math


def run(r):
    passed = []
    def test(label, ok):
        if not ok:
            raise AssertionError(label)
        passed.append(label)
    def fails(label, call):
        try:
            call()
        except ValueError:
            passed.append(label)
            return
        raise AssertionError(label)
    def close(a, b):
        return math.isclose(a, b, rel_tol=0, abs_tol=1e-14)

    expected = ('00000', '10000', '11000', '11100', '11110')
    for t, z in zip(range(-2, 3), expected):
        opening = dict(QQQ=F(40), SPY=F(70))
        terminal = dict(QQQ=F(40) * F(101+t, 100), SPY=F(70) * F(101, 100))
        actual = r.spread(opening, terminal, 'QQQ-SPY')
        test(f'strict event at {t}', actual == t and r.mask(actual) == z)
    test('threshold approached from above', r.mask(F(2) + F(1, 10**40)) == '11111')
    test('floor and clamp', r.rms([0]*6) == .05 and r.tail(0, .05) == (.99, .99, .5, .01, .01))
    test('upper normal tail', close(r.tail(0, 1)[3], 0.15865525393145707))
    series = [10.0] * 24 + [1.0] * 6
    first = r.issue(series, [])
    test('RMS includes early observations', close(first[0][0][3],
         .5 * math.erfc(1 / math.sqrt(2 * (2406/30)))))
    test('RMS is uncentered and recent', first[1][0] == r.tail(0, 1))
    test('recent mean half, correct direction', close(first[2][0][2], .6914624612740131)
         and close(first[3][0][2], .3085375387259869))
    test('no warm-up losses', first[4] == first[5] and first[5][1] == (.25,) * 4)
    test('exact equal direction tie', first[4][0][2] == .5)
    test('center sign tie credits', [r.sign(.5, 0), r.sign(.5, 1), r.sign(.51, 1),
                                    r.sign(.49, 1)] == [.5, .5, 1, 0])
    test('full and center losses', r.settle(first, 0)[6][3:] == (.25, .25)
         and close(r.settle(first, 3)[2][3], sum((1-p)**2 for p in first[2][0])/5))
    test('no prior event leakage', r.settle(first, -3)[2][1:3] == r.settle(first, 3)[2][1:3]
         and r.settle(first, -3)[2][3] != r.settle(first, 3)[2][3])
    penalty = (0., 0., 0., .25)
    neutral = (0., 0., 0., 0.)
    test('sum of losses and multiplier', close(r.weights([penalty] * 2)[3],
                                            math.exp(-2) / (3 + math.exp(-2))))
    test('26th prior score retained', r.weights([penalty] + [neutral] * 25)[3] < .25)
    test('27th prior score evicted', r.weights([penalty] + [neutral] * 26) == (.25,) * 4)
    test('Panel responds to earlier losses', r.issue(series + [1.], [penalty])[5][0][2] > .5)
    fails('warm-up score rejected', lambda: r.issue(series, [penalty]))
    fails('missing prior score rejected', lambda: r.issue(series + [1.], []))
    bins = r.reliability([(.5, 1), (.5, 0), (.99, 1)])
    test('boundary and empty bins', len(bins) == 10 and bins[4]['n'] == 0
         and bins[5]['rate'] == .5 and bins[9]['n'] == 1)
    header = 'Date,QQQ,SPY,GLD,XLE,NVDA,GOOGL,EXTRA\n'
    values = ['1'] * 7
    def rows(dates, fields=values):
        return (header + ''.join(str(d) + ',' + ','.join(fields) + '\n' for d in dates)).encode()
    start = date(2014, 12, 31)
    days = [start + timedelta(days=j) for j in range(2901)] + [date(2026, 7, 17)]
    test('one trailing session', len(r.read_sheet(rows(days))[1]) == 291)
    fails('missing day', lambda: r.read_sheet(rows(days[:1])))
    fails('duplicate day', lambda: r.read_sheet(rows([start, start] + days[2:])))
    fails('reversed day', lambda: r.read_sheet(rows([start, start-timedelta(days=1)] + days[2:])))
    fails('missing column', lambda: r.read_sheet(rows(days, values[:6])))
    for i, value in enumerate(['nan', 'inf', '0', '-1', '']):
        fails('bad value even in unused column ' + str(i),
              lambda: r.read_sheet(rows(days, values[:6] + [value])))

    # A single SPY perturbation must affect three targets and leave the fourth alone.
    levels = [dict.fromkeys(('QQQ', 'SPY', 'GLD', 'XLE', 'NVDA', 'GOOGL'), F(1))
              for _ in range(33)]
    base = [r.replay(levels, p, until=31) for p in r.PAIRS]
    levels[31]['SPY'] = F(1, 2)
    perturbed = [r.replay(levels, p, until=31) for p in r.PAIRS]
    test('shared SPY and independent stock pair paths', [b != p for b, p in zip(base, perturbed)]
         == [True, True, True, False])
    test('terminal changes next opening only after issuance', all(
        b[30][0][1:3] == p[30][0][1:3] and b[30][0][0] != p[30][0][0]
        and b[31][0][1] != p[31][0][1] for b, p in zip(base[:3], perturbed[:3])))
    return passed
