"""Synthetic, isolated checks for the PIP-235 rule. No prices or account access."""
from pathlib import Path
import sys, json, random, math, hashlib, importlib.util
from fractions import Fraction
from collections import Counter

BASE = Path(__file__).resolve().parent
assert __debug__ and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
NAMES = ("COST", "JNJ", "JPM", "KO", "SPY", "WMT", "XOM")


def module(path):
    spec = importlib.util.spec_from_file_location("tested", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    assert result.NAME == "Downside resilience" and result.SYMBOLS == NAMES
    return result


def seq(*points):
    assert 1 <= len(points) <= 13
    return tuple(float(v) for v in (*points, *([points[-1]] * (13 - len(points)))))


def book(market, default=None, **kwargs):
    return {s: market if s == "SPY" else kwargs.get(s, default or seq(100))
            for s in NAMES}


def check_both(readers, history, expected):
    signature = repr(history)
    for reader in readers:
        try:
            result = reader.weights(history)
        except ValueError:
            if expected is not None:
                raise
        else:
            assert result == expected and type(result) is dict, (result, expected)
            assert set(result) <= set(NAMES) and all(type(k) is str for k in result)
            assert all(type(v) is int and 0 < v <= 10000 for v in result.values())
            assert sum(result.values()) <= 10000
            assert all(n == "SPY" or b == 1000 for n, b in result.items())
            assert len(set(result) - {"SPY"}) <= 3
            assert result == reader.weights(history)
        assert repr(history) == signature


def exact_reference(h):
    # A different, quadratic maximum-drawdown formulation for test data.
    ratios = {n: [Fraction(a) / Fraction(b) for a, b in zip(v[1:], v)]
              for n, v in h.items()}
    depth = {n: min(Fraction(x) / Fraction(y)
                    for i, x in enumerate(v) for y in v[:i + 1])
             for n, v in h.items()}
    candidates = []
    for n, v in h.items():
        score = sum(1 if stock > spy else -1
                    for stock, spy in zip(ratios[n], ratios["SPY"]) if spy < 1)
        if v[0] < v[-1] and depth["SPY"] < depth[n] and score > 0:
            candidates.append((-depth[n], -score, n))
    names = [v[2] for v in sorted(candidates)[:3]]
    result = dict.fromkeys(names, 1000)
    if h["SPY"][-1] > h["SPY"][0]:
        result["SPY"] = 10000 - len(names) * 1000
    return result


def fixed():
    a = seq(100, 80, 110)
    good = seq(100, 100, 101)
    tie = {"COST": 1000, "JNJ": 1000, "JPM": 1000, "SPY": 7000}
    full = {"SPY": 10000}
    yield "flat_cash", book(seq(1), good), {}
    yield "rising_no_test", book(seq(*range(1, 14)), good), full
    yield "falling_no_stock", book(seq(*range(13, 0, -1))), {}
    yield "alphabet_and_cap", book(a, good), tie
    yield "ticker_order", dict(reversed(list(book(a, good).items()))), tie
    yield "negative_index", book(seq(100,80,90), KO=good), {"KO":1000}
    yield "flat_index", book(seq(100,80,100), WMT=good), {"WMT":1000}
    yield "weak_recovery", book(a, XOM=seq(100,92,100)), full
    yield "annual_equal", book(a, KO=seq(100,100,100)), full
    yield "equal_depth", book(a, WMT=seq(100,95,80,101)), full
    yield "lower_depth", book(a, WMT=seq(100,95,81,101)), {"WMT":1000,"SPY":9000}
    yield "late_bad_depth", book(a, COST=seq(100,110,150,111)), full
    yield "half_tied", book(seq(100,80,100,95,101), KO=seq(100,90,100,95,101)), full
    yield "strictly_more", book(seq(100,80,100,95,101), KO=seq(100,90,100,96,101)), {"KO":1000,"SPY":9000}
    c = book(seq(100,80,100,95,100,90,102), JNJ=good, JPM=good,
             WMT=seq(100,90,100,100,100,100,101),
             COST=seq(100,90,100,95,100,100,101))
    yield "outperformance_tiebreak", c, {"JNJ":1000,"JPM":1000,"WMT":1000,"SPY":7000}
    c = dict(c, COST=seq(100,91,100,95,100,100,101))
    yield "depth_before_count", c, tie
    x = math.ulp(0.)
    y = sys.float_info.max
    yield "subnormal_and_huge", book(seq(2*x,x,y),seq(x,2*x,y)), tie
    yield "reversed_extremes", book(seq(y,x,2*x),KO=seq(x,x,y)), {"KO":1000}
    z = math.nextafter(1.,0.)
    yield "one_tick", book(seq(1,z,2),KO=seq(1,1,math.nextafter(1.,2.))), {"KO":1000,"SPY":9000}
    yield "one_bad_survivor", book(a,KO=good), {"KO":1000,"SPY":9000}


def invalid():
    class S(str): pass
    class D(dict): pass
    class T(tuple): pass
    class F(float): pass
    h = book(seq(1))
    for bad in [None, [], (), True, 5, h.keys(), D(h)]:
        yield bad
    for key in NAMES:
        g = {n: h[n] for n in NAMES if n != key}
        yield g
        yield {**g,S(key):seq(1)}
        yield {**g,42:seq(1)}
        for v in (None, [], T(seq(1)), list(seq(1)), seq(1)[:-1], seq(1)+(1.,)):
            yield {**h,key:v}
        for j in range(13):
            for bad in (math.nan, math.inf, -math.inf, 0., -0., -1., True, 1, '1', None, F(1)):
                series = seq(1)
                yield {**h,key:series[:j]+(bad,)+series[j+1:]}
    yield {**h, "MISSING":seq(1)}


def synthetic(rng, i):
    def series():
        if i%6 == 1:
            return tuple(math.ldexp(rng.uniform(.5,1), rng.randint(-1073,1023)) for _ in range(13))
        if i%6 == 2:
            return tuple(float(rng.choice((95, 100, 105))) for _ in range(13))
        if i%6 == 3:
            return tuple(rng.choice((1., math.nextafter(1.,2.), math.nextafter(1.,0.))) for _ in range(13))
        path = [100.]
        for _ in range(12): path.append(path[-1]*rng.uniform(.6,1.5))
        return tuple(path)
    h = {n:series() for n in NAMES}
    if i%6 == 4: h['JNJ'] = h['JPM'] = h['COST'] = h['XOM'] = h['KO']
    return h


def run(compare=False):
    paths = ["rule.py", "independent/rule.py"][:1+int(compare)]
    readers = [module(BASE/p) for p in paths]
    inputs = hashlib.sha256()
    counts = Counter()
    fixed_names = []
    for name, h, expected in fixed():
        assert expected == exact_reference(h), name
        check_both(readers,h,expected)
        counts['explicit'] += 1
        fixed_names.append(name)
    for h in invalid():
        check_both(readers,h,None)
        counts['invalid'] += 1
    rng = random.Random(2351306)
    profile = Counter()
    for i in range(2100):
        h = synthetic(rng,i)
        expected = exact_reference(h)
        inputs.update(repr((i,h,sorted(expected.items()))).encode('ascii'))
        check_both(readers,h,expected)
        profile[str(len(set(expected)-{'SPY'}))] += 1
        counts['generated'] += 1
        if i%6 != 1:
            scaled = {s:tuple(math.ldexp(v, (j-3)*100) for v in h[s])
                      for j,s in enumerate(NAMES)}
            check_both(readers,scaled,expected)
            counts['scale'] += 1
    # Hypothetical only. The selected 10% name could also be 4% of the fund.
    failure = book(seq(100,80,110), KO=seq(100,100,101))
    direct, fund = (readers[0].weights(failure)[s] for s in ('KO', 'SPY'))
    lookthrough = Fraction(direct) + Fraction(fund*4,100)
    assert lookthrough == 1360
    # Omit an eligible future failure from one universe. Its identical-history
    # substitute lives, hence the return difference comes entirely from selection.
    # Reassign identical qualifying and inactive histories to two symbols.
    # These symbols stand in for anonymous slots, not actual company outcomes.
    substitute = dict(failure, KO=failure['XOM'], XOM=failure['KO'])
    check_both(readers, failure, {"KO":1000, "SPY":9000})
    check_both(readers, substitute, {"XOM":1000, "SPY":9000})
    terminal_factor = dict(SPY=1, KO=0, XOM=1)
    def terminal(holdings):
        return sum(Fraction(40000*w*terminal_factor[s], 10000) for s,w in holdings.items())
    loss_if_no_recovery = (terminal(readers[0].weights(substitute))
                           - terminal(readers[0].weights(failure)))
    assert loss_if_no_recovery == 4000
    return dict(rules={p:hashlib.sha256((BASE/p).read_bytes()).hexdigest() for p in paths},
                comparisons=counts,candidate_counts=profile,fixture_names=fixed_names,
                scenario_input_sha256=inputs.hexdigest(),
                hypothetical_overlap_bps=int(lookthrough),
                hypothetical_omitted_failure_loss_usd=int(loss_if_no_recovery))


if __name__ == "__main__":
    assert sys.argv[1:] in ([],['compare'])
    print(json.dumps(run(bool(sys.argv[1:])),indent=2,sort_keys=True))
