"""Price-free adversarial checks for the independent calendar."""
from math import floor
from collections import Counter
from sources import START, SYMBOLS, Bar, decode_bar, require
from replay import play, PRICES, Review, rank, choose, omit, omissions, INITIAL, Charges


def bar(o=100., h=101., l=99., c=100.):
    return Bar(float(o), float(h), float(l), float(c), 100., 3, 50.)


A, B = SYMBOLS[:2]
UP = Review(1, A, 7, 5)
DOWN = Review(-1, A, 7, 2)
NO_DOWN = Review(-1, None, 7, 2)
NO_UP = Review(1, None, 7, 5)
OTHER = Review(1, B, 7, 6)
QUIET = Review(0, None, 7, 3)
RATE = PRICES['standard']


def fixture(reviews=None, bars=None, length=96, rule='persist', broken_sol=None):
    tape = {s: [bar()] * length for s in (A, B, 'SOLUSDT')}
    if broken_sol is not None:
        tape['SOLUSDT'][broken_sol] = None
    for k, b in (bars or {}).items():
        tape[A][k] = b
    votes = {t: QUIET for t in range(START, START + length, 6)}
    votes[START] = UP
    for k, v in (reviews or {}).items():
        votes[START + k] = v
    return play(tape, votes, START, START + length, rule, RATE, trace=True)


def check():
    passed = []
    def expect(name, value):
        require(value, name)
        passed.append(name)

    def first(name, result, sale_h, reason, extensions):
        row = result['trades'][0]
        expect(name, row[2] == (START + 1) * 3600 and row[3] == (START + sale_h) * 3600
               and row[4] == reason and result['extensions'][0] == extensions)

    first('two missed nominations', fixture(), 25, 'change', 0)
    first('prior pick bridges neutral breadth', fixture({18: UP}), 31, 'change', 1)
    first('current pick bridges next neutral breadth', fixture({24: UP}), 37, 'change', 2)
    first('other leader allowed for one review', fixture({18: UP, 24: OTHER}), 31, 'change', 1)
    first('opposite breadth veto despite no new leader', fixture({18: UP, 24: NO_DOWN}), 25, 'change', 0)
    first('opposite breadth veto despite same asset', fixture({18: UP, 24: DOWN}), 25, 'change', 0)
    first('same symbol in wrong prior branch cannot renew', fixture({18: DOWN, 24: NO_UP}), 25, 'change', 0)
    first('downward entry with support', fixture({0: DOWN, 18: DOWN}), 31, 'change', 1)
    first('earlier than last two reviews ignored', fixture({12: UP}), 25, 'change', 0)
    first('baseline always expires', fixture({18: UP, 24: UP}, rule='baseline'), 25, 'time', 0)
    first('limit before signal change and boundary', fixture({k: UP for k in range(18, 72, 6)}, length=78),
          73, 'limit', 8)
    first('change before boundary', fixture(length=31), 25, 'change', 0)
    first('would renew but exit exactly one hour too late', fixture({24: UP}, length=31), 25, 'boundary', 0)
    first('extension with final exit inside window', fixture({24: UP}, length=32), 31, 'boundary', 1)
    first('same hour stop blocks purchase', fixture({6: UP}, {6: bar(l=85)}), 6, 'stop', 0)
    result = fixture({6: UP, 12: UP}, {6: bar(l=85)})
    expect('next review can buy after same-hour block', result['overlap'] == 1
           and [r[0]//3600 - START for r in result['trades']] == [0, 12])
    first('entry-hour threshold inclusive', fixture(bars={1: bar(l=85)}), 1, 'stop', 0)
    stop_review = fixture({24: UP}, {24: bar(l=83)})
    first('stop overrides pending extension', stop_review, 24, 'stop', 0)
    expect('review-hour stop counts full hour', stop_review['principal_hours'] == 24 * 620_000)
    next_stop = fixture({24: UP}, {25: bar(74, 81, 73, 80)})
    first('stop after valid extension', next_stop, 25, 'stop', 1)
    expect('gap at original exit uses worse open', next_stop['trades'][0][6] == 0.74
           and next_stop['principal_hours'] == 25 * 620_000)
    at_due = fixture(bars={25: bar(105, 110, 42, 49)})
    first('scheduled sale ignores its hourly low', at_due, 25, 'change', 0)
    expect('sale-hour close ignored in mark', at_due['trades'][0][6] == 1.05
           and at_due['marked_draw'] == -RATE.result(620_000, 1))
    stop_mark = fixture(bars={2: bar(100, 180, 44, 179)})
    expect('stopped-hour close not marked', stop_mark['marked_draw'] == -RATE.result(620_000, 0.85))
    peaked = fixture(bars={2: bar(100, 201, 98, 200), 3: bar(100, 102, 86, 90)})
    expect('pre-sale marked drawdown uses exit net', peaked['marked_draw'] ==
           RATE.result(620_000, 2.0) - RATE.result(620_000, .9)
           and peaked['draw'] == -RATE.result(620_000, 1))
    # A delayed sale can be dominated by a reversal.
    bad = {25: bar(110, 111, 109, 110), 26: bar(84, 91, 80, 87)}
    keep = fixture({18: UP, 30: UP}, bad)
    original = fixture({18: UP, 30: UP}, bad, rule='baseline')
    expect('reversal after extension turns a winner into a loss', original['trades'][0][7] > 0 >
           keep['trades'][0][7] and keep['net'] < original['net'])
    # Explicitly net a same-name purchase. Exposure and exit marks still matter.
    reversal = {25: bar(110, 111, 109, 110), 32: bar(84, 91, 80, 87)}
    saved = fixture({24: UP, 30: UP}, reversal)
    traded = fixture({24: UP, 30: UP}, reversal, rule='baseline')
    expect('one less round trip can still lose more', saved['n'] == 1 and traded['n'] == 2
           and saved['net'] < traded['net'] and saved['principal_hours'] > traded['principal_hours'])
    missed = fixture({6: UP}, {1: None})
    expect('missing entry cancels no future choice', missed['missing_entry'] == 1
           and missed['trades'][0][0] == (START+6)*3600)
    for missing_i in (7, 25):
        unknown = fixture({30: UP}, {missing_i: None})
        expect('missing held bar or sale at hour ' + str(missing_i), unknown['net'] is None and
               unknown['trades'] == [] and unknown['free'] == INITIAL - 623_100
               and unknown['outstanding'] == 623_100 and unknown['reviews'] == 1 + missing_i//6)
    expect('passive coverage required inside hold', fixture(broken_sol=10)['sol'] is None)
    expect('late entry never admitted', fixture(length=25)['late'] == 1 and not fixture(length=25)['trades'])
    expect('10 percent allowance at 62 cents', RATE.size(6_262_000)==620_000
           and RATE.size(6_261_999)==610_000)
    expect('minimum 42 cents includes fees', RATE.size(4_262_000)==420_000 and RATE.size(4_261_999)==0)
    expect('higher fees adjust size', PRICES['stress'].size(6_314_009)==610_000)
    expect('one cent ticket precision', all(PRICES['lower'].size(v) % 10_000 == 0
           for v in range(4_000_000, 8_000_000, 49_999)))
    expect('no positive omission is not a result boost', at_due['best_id']==START*3600
           and fixture()['best_id'] is None and fixture()['without_best']==fixture()['net'])
    free = Charges(0, 0)
    tie = [[k, name, 0, 0, 'time', 620_000, 1.5, 310_000, 0] for k,name in enumerate((B,A))]
    tie_result = omissions(tie, free)
    expect('earliest winner and alphabetical coin ties', tie_result['best_id'] == 0 and
           tie_result['best_asset'] == A and tie_result['without_best'] == tie_result['without_asset'] == 310_000)
    resize_test = [[t, A, 0, 0, 'time', 620_000, r, 0, 0]
                   for t,r in enumerate([2.0, 0.1, 0.1, 0.1, 0.1, 1.5])]
    shrink = omit(resize_test, free, lambda row: row[0] == 0)
    expect('earlier omission changes next principal', shrink['resized'] == 1 and
           shrink['net'] == -4*558_000 + 285_000)
    # Strict branch criteria, including exact ties and a deliberately limited roster.
    winning = (0.10, 0.03, 0, 1)
    unchanged = (0, 0, 0, 0.5)
    options = {B: winning, A: winning, 'C': winning, 'D': unchanged, 'E': unchanged}
    expect('60 percent chooses alphabetically', choose(options) == Review(1,A,5,3))
    expect('three names cannot trigger a signal', choose({k: winning for k in 'abc'}).symbol is None)
    options['C'] = (0, 0, -1.75, .39)
    options['D'] = (0, 0, -2, .40)
    expect('40 percent branch strict thresholds', choose(options) == Review(-1,None,5,2))
    options['C'] = (0,0,-1.76,.3999)
    expect('strict qualifying dip', choose(options).symbol == 'C')
    series = {s: [bar()] * 170 for s in SYMBOLS}
    for s in SYMBOLS[:5]:
        series[s][167] = bar(h=120, c=119)
    first_pick = rank(series,START+168)
    for s in SYMBOLS:
        series[s][168:] = [None,None]
    expect('current and future hours invisible at ranking', first_pick.symbol == A and
           first_pick == rank(series,START+168))
    # Aggregate could be legal while the remaining trader side is out of bounds.
    fields = ['0','2','3','1','2','80','3599999999','170','100','79','159','0']
    try:
        decode_bar(fields,0)
    except ValueError as err:
        expect('unreasonable residual volume', str(err) == 'split')
    else:
        raise AssertionError('invalid quote split accepted')
    fields[9:11] = ['70','150']
    expect('valid taker and residual amounts', decode_bar(fields,0).count == 100)
    fields[0] = '1'
    try:
        decode_bar(fields,0)
    except ValueError as err:
        expect('shifted timestamp refused', str(err) == 'clock')
    else:
        raise AssertionError('shifted opening accepted')
    return {'count':len(passed), 'passed':passed, 'counterexample':{
        'description':'110 at original expiry, 84 gap in the first extra six hours. Same initial 100 entry.',
        'persist_first_net':keep['trades'][0][7], 'baseline_first_net':original['trades'][0][7]},
        'fewer_sales_example': {'description':'Original sell at 110, rebuy at 100, both hit 84 gap.',
                                'baseline_sales':traded['n'], 'persist_sales':saved['n'],
                                'baseline_net':traded['net'], 'persist_net':saved['net'],
                                'baseline_hours':traded['principal_hours']//620_000,
                                'persist_hours':saved['principal_hours']//620_000}}
