"""Synthetic truth checks for the archived public spot panel. Python -I -B.

No application import, observations, services or output files. Read only the
pure price-rule module. By default test all joint profiles for majors and all
component witnesses for every team. Add --all for every joint team profile.
"""
import importlib.util
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from types import SimpleNamespace as Spot


sys.dont_write_bytecode = True
source = Path(__file__).resolve().parents[2] / 'pip-marks/agents/spot_panel.py'
spec = importlib.util.spec_from_file_location('frozen_public_spot_panel', source)
panel = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = panel
spec.loader.exec_module(panel)

NOW = 1000000
BASES = dict(majors='ETH', networks='ADA', scaling='ARB', defi='AAVE', ai='TAO',
             infrastructure='LINK', gaming='GALA', payments='LTC', memes='DOGE')
Y, N, W = 'YES', 'NO', 'WAIT'
BIN, TRI = (Y, N), (Y, N, W)
assert set(BASES) == set(panel._RULES)
assert panel.AGENTS == ('MARKET_RISK', 'LIQUIDITY_DATA', 'TURNOVER', 'ACTIVITY',
                        'DIRECTION', 'RANGE_POSITION', 'VWAP', 'OVEREXTENSION',
                        'BEST_BID', 'BEST_ASK', 'CHANGE_5M', 'CHANGE_15M')
assert panel.VETOES == panel.AGENTS[:2]


def geometry(r, pos, ext, vwap, wide=False):
    # Low=100. Return high, last and VWAP. All open/anchor offsets fit inside.
    if wide:
        p = {(N, Y): 103, (N, N): 120, (Y, N): 160}[pos, ext]
        return 200, p, (101 if vwap == Y else 180)
    x, q = (.32 if ext == Y else .49), (.65 if pos == Y else .51)
    p = 100 + x*r
    return 100 + x*r/q, p, p + (-.04 if vwap == Y else .04)*r


def history(p, five, fifteen):
    # Oldest first, no gap over 140 seconds. Each missing window is skipped.
    short, long = (400 if five == W else 380), (890 if fifteen == W else 920)
    anchor = {short: five, long: fifteen}
    return [(NOW-age, p*(.999 if anchor.get(age) == Y else 1.001))
            for age in (1150, 1020, long, 790, 660, 520, short, 260, 130)]


def make(team, ballot, self_btc=False, wide=False):
    m, liq, turn, acts, d, pos, v, ext, buy, sell, five, fifteen = ballot
    t = panel._RULES[team]
    base = 'BTC' if self_btc else BASES[team]
    high, p, avg = geometry(t.range_pct, pos, ext, v, wide)
    opening = p*(.999 if d == Y else 1.001)
    if self_btc and m == N:
        assert team == 'majors'
        if pos == ext == Y:
            assert d == N
            high, p, avg, opening = 110.5, 105.8, (105 if v == Y else 106), 110.4
        else:
            high, p, avg = geometry(t.range_pct, pos, ext, v, True)
            opening = p*(.999 if d == Y else 1.001)
    spread = t.spread_bps*(.5 if liq == Y else 1.5)
    def level(x, vote):
        return 2*x if vote == Y else x//2
    s = Spot(base=base, quote='USDT', symbol=base+'USDT', at=NOW,
             low=100, high=high, price=p, vwap=avg, pct24=100*(p/opening-1),
             bid=p*(1-spread/20000), ask=p*(1+spread/20000),
             volume=level(t.turnover, turn), trades=level(t.trades, acts),
             bid_usd=level(t.side, buy), ask_usd=level(t.side, sell), minimum=5)
    h = history(p, five, fifteen)
    assert all(s.low < a < high for a in (opening, avg, p, *(a for _, a in h)))
    # The independent benchmark can have an implied open of 100/(1+pct/100).
    btc = None if m == W else Spot(
        base='BTC', symbol='BTCUSDT', quote='USDT', at=NOW, price=100,
        low=90, high=110, vwap=100, pct24=(1 if m == Y else -5),
        volume=50000000, trades=100000, bid=99.99, ask=100.01,
        bid_usd=10000, ask_usd=10000, minimum=5)
    return s, (s if self_btc else btc), h


def check(team, ballot, self_btc=False, wide=False):
    s, btc, h = make(team, ballot, self_btc, wide)
    result = panel.evaluate(s, team, btc, h, NOW)
    actual = tuple(x['vote'] for x in result['votes'])
    assert actual == ballot, (team, self_btc, actual, ballot)
    y, w = ballot.count(Y), ballot.count(W)
    assert (result['yes'], result['waiting']) == (y, w)
    assert result['passed'] == (y >= 10 and w == 0 and ballot[:2] == (Y, Y))
    return y, w, result['passed']


def components(team):
    t = panel._RULES[team]
    # 55% of each range threshold exceeds the extension cap.
    assert .39 < t.rise_pct/t.range_pct < .467 and .55*t.range_pct > t.rise_pct
    for pos, ext, v, d in product(BIN, repeat=4):
        for m in TRI:
            check(team, (m,Y,Y,Y,d,pos,v,ext,Y,Y,Y,Y))
        if pos != Y or ext != Y:
            # Good BTC, so only span can account for this market veto.
            b = (Y,Y,Y,Y,d,pos,v,ext,Y,Y,Y,Y)
            s, btc, h = make(team, b, wide=True)
            actual = tuple(x['vote'] for x in panel.evaluate(s, team, btc, h, NOW)['votes'])
            assert actual == (N,) + b[1:]
    for a,b,c,d,e in product(BIN, repeat=5):
        check(team, (Y,a,b,c,Y,Y,Y,Y,d,e,Y,Y))
    for a,b in product(TRI, repeat=2):
        check(team, (Y,)*10 + (a,b))


def joint(team, self_btc=False):
    counts = Counter()
    for b in product((BIN if self_btc else TRI), *([BIN]*9), TRI, TRI):
        if self_btc and b[0] == N and b[4] == b[5] == b[7] == Y:
            continue  # impossible by the range proof and the negative BTC floor
        y, w, passed = check(team, b, self_btc)
        counts['total'] += 1
        counts['complete'] += int(w == 0)
        if y >= 10:
            counts[f'high_wait{w}'] += 1
        if passed:
            counts[f'pass{y}'] += 1
    assert tuple(counts[k] for k in ('total','complete','high_wait0','high_wait1','high_wait2')) == (
        (8640,3840,70,22,1) if self_btc else (13824,4096,79,36,3))
    assert [counts[f'pass{k}'] for k in (10,11,12)] == [45,10,1]
    print(team, 'BTC' if self_btc else BASES[team], dict(counts))


def missing_checks():
    s, btc, h = make('majors', (Y,)*12)
    def anchors(ages):
        pts = [(NOW-a, s.price) for a in sorted(ages, reverse=True)]
        return tuple(sorted(v[0] for v in panel._changes(pts, s)[0].values()))
    for d, target in ((20,(300,)), (21,(315,903)), (65,(325,910)), (98,(980,)),
                      (111,(333,)), (145,()), (150,(300,900)), (151,())):
        assert anchors(range(d, min(2400, 43*d)+1, d)) == target
    assert anchors((150,300,450,600,750,900)) == (300,900)
    assert anchors((151,300,450,600,750,900)) == ()
    assert anchors((120,240,300,390,510,630,750,870,900,990)) == (300,900)
    assert anchors((130,260,390,510,630,750,870,990)) == (390,990)
    assert panel.evaluate(s, 'majors', None, h, NOW)['waiting'] == 1
    assert panel.evaluate(s, 'majors', btc, [], NOW)['waiting'] == 2
    assert panel.evaluate(s, 'majors', None, [], NOW)['waiting'] == 3
    s.high = s.low = s.price = s.vwap
    assert panel.evaluate(s, 'majors', btc, h, NOW)['waiting'] == 12


if __name__ == '__main__':
    for team in BASES:
        components(team)
        if team == 'majors' or '--all' in sys.argv:
            joint(team)
    joint('majors', True)
    missing_checks()
    print('Passed synthetic profiles, nine-team components, span and missing-input checks.')
