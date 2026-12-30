"""Pre-reader expectations for synthetic evidence only. No application imports or requests."""
from ast import Assign, Name, literal_eval, parse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[3] / 'operator'
PLAN = '700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860'
BASE = '4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897'


def same(a, b):
    """Distinguish JSON numbers, strings and booleans at evidence boundaries."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], v) for k, v in b.items())
    return a == b


def profiles():
    assert sha256((ROOT/'sixty/Plan.md').read_bytes()).hexdigest() == PLAN
    text = (ROOT/'study/release.py').read_bytes()
    assert sha256(text).hexdigest() == BASE
    raw = {s.targets[0].id: s.value for s in parse(text).body
           if isinstance(s, Assign) and isinstance(s.targets[0], Name)}
    def fields(name):
        return {kw.arg: literal_eval(kw.value) for kw in raw[name].keywords}
    assert raw['EIGHT'].args[0].id == 'REFERENCE'
    ref = fields('REFERENCE')
    eight = deepcopy(ref) | fields('EIGHT')
    assert all(ref[k] is False for k in ('funded','connected','authorized','armed','pending'))
    assert ref['reference_only'] and ref['cash'] == ref['equity'] == 10.
    assert eight['reference_only'] and eight['funded'] and eight['risk_mode'] == 'balance_no_pause'
    assert eight['cash'] == 7.4 and eight['equity'] == 8. and eight['capital_exact'] == '8.00'
    return ref, eight


def size(market, profile):
    # Only the three full-cash tiers of the frozen arithmetic examples.
    def between(x, lo, hi):
        return type(x) in (int, float) and lo <= x <= hi
    calm = (between(market['btc'], -2, 100) and between(market['sol'], -3, 100)
            and between(market['volatility'], 0, 12))
    tier = 500
    if calm and between(market['depth'], 50000, 1e20):
        tier = 750
        if market['depth'] >= 100000 and between(market['whales'], 3, 1e20):
            tier = 1000
    return int(profile['equity'])*100*tier


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    ref, eight = profiles()
    identity = dict(position=1, slot=2, mint=3, pool=4, batch=5)
    market = dict(btc=-2, sol=-3, volatility=12, depth=50000, whales=0)
    assert size(market, eight) == 600000 and size(market, ref) == 750000
    tiers = [(dict(depth=49999), 400000), (dict(depth=100000, whales=3), 800000),
             (dict(depth=100000, whales=2), 600000), (dict(btc=-2.001), 400000),
             (dict(sol=-3.001), 400000), (dict(volatility=12.001), 400000)]
    assert all(size(market | changes, eight) == expected for changes, expected in tiers)
    sample = deepcopy(dict(transport=ref, arithmetic=eight, original=identity, proof=dict(identity),
                      review=dict(identity), market=market, at_review=dict(market),
                      plan=dict(native=600000, comparison=750000, guard=600000, entry=600000),
                      pair=dict(method='Order', requested=74, buy_bps=74, sell_bps=74,
                                nominal=1000000, guaranteed=992600, sold=992600,
                                rate=1.0, review_rate=1.0, entry_raw=600000)))

    def check(r):
        for k, expected in [('transport',ref), ('arithmetic',eight), ('original',identity),
                            ('proof',identity), ('review',identity), ('market',market), ('at_review',market)]:
            if not same(r[k], expected):
                return False
        native = size(r['market'], r['arithmetic'])
        compare = size(r['market'], ref)
        if native != 600000 or not same(r['plan'], dict(native=native, comparison=compare,
                                                      guard=native, entry=native)):
            return False
        q = r['pair']
        return (q['method']=='Order' and all(same(q[k], 74) for k in ('requested','buy_bps','sell_bps'))
                and same(q['entry_raw'], native) and same(q['sold'], q['guaranteed'])
                and all(type(q[k]) is int and 0 < q[k] < 2**64 for k in ('nominal','guaranteed'))
                and q['nominal'] * 9926 == q['guaranteed'] * 10000
                and same(q['rate'], 1.0) and same(q['review_rate'], q['rate']))

    assert check(sample)
    cases = {
        'transport': dict(connected=True, armed=True, authorized=True, pending=True, funded=True,
                          cash=7.4, equity=8., reference_only=False, positions=[1], stale=[1],
                          protective_stops_active=True, halt_until=1, entry_strategy='synthetic'),
        'arithmetic': dict(cash=10., equity=10., capital_exact='10.00', risk_mode='fixed', funded=False),
        'proof': dict(position=True, slot=1, mint=4, pool=3, batch=6),
        'review': dict(position=2, slot=3, mint=5, pool=6, batch=7),
        'at_review': dict(depth=50001, btc=0, sol=0, volatility=11, whales=1),
        'plan': dict(native=400000, comparison=600000, guard=750000, entry=800000),
        'pair': dict(method='Build', requested=75, buy_bps=73, sell_bps=75, sold=1000000,
                     guaranteed=992599, rate=1.001, review_rate=.999, entry_raw=600000.0),
    }
    for group, changes in cases.items():
        for field, value in changes.items():
            changed = deepcopy(sample)
            changed[group][field] = value
            assert not check(changed), (group, field)
    for group, field in [('plan','native'), ('plan','guard'), ('plan','entry'),
                         ('pair','entry_raw'), ('pair','sold')]:
        for step in (-1, 1):
            changed = deepcopy(sample)
            changed[group][field] += step
            assert not check(changed), (group, field, step)
    assert not check(sample | dict(transport=deepcopy(eight)))
    assert not check(sample | dict(arithmetic=deepcopy(ref)))
    return dict(stage='expectations', synthetic_positive=1, adverse={k: len(v) for k,v in cases.items()},
                total_adverse=sum(map(len, cases.values()))+12, unit_drift=10, profile_swaps=2,
                sizing_boundaries=len(tiers),
                transport_funded=ref['funded'], native_raw=size(market,eight),
                comparison_raw=size(market,ref), wrapper_tested=False, requests=0)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
