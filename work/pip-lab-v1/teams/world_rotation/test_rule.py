"""Execute only on synthetic histories with isolated Python 3.12."""
import ast
import datetime
import hashlib
import importlib.util
import itertools
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PIN = '75845214b81284304e967bfa0ad3f8254c2b7d12860e6d067c328844abd48f84'
REF = '7f839b4ad674ab26dec60e24061163e62e6d6c3e63db775e3b4916d47fde7996'
KEYS = ('EEM', 'EFA', 'GLD', 'IEF', 'IWM', 'SPY')


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def pin(p, h, name):
    assert digest(p) == h
    for f, expected in json.loads(p.read_bytes())[name].items():
        assert digest(p.parent / f) == expected


def load(path, name):
    body = path.read_text(encoding="utf8")
    assert len(body.splitlines()) < 150
    for node in ast.walk(ast.parse(body)):
        if isinstance(node, ast.Import):
            assert all(a.name in ('math', 'decimal', 'statistics') for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module in ('math', 'decimal', 'statistics') and node.level == 0
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SYMBOLS == KEYS and module.NAME == 'Global breadth'
    return module.weights


def bars(old=1., recent=1., end=1.):
    return (old,) + (1.,) * 8 + (recent, 1., 1., end)


def run():
    pin(HERE / 'Method.json', PIN, 'inputs')
    pin(HERE / 'independent/Seal.json', REF, 'files')
    profiles = (load(HERE/'rule.py', 'original'),
                load(HERE/'independent/rule.py', 'reference'))
    counts = {}
    sha = hashlib.sha256()

    def success(group, series, expected):
        before = tuple(series.items())
        for model in profiles:
            allocation = model(series)
            assert before == tuple(series.items())
            assert type(allocation) is dict and allocation == expected, (group, allocation, expected)
            assert all(type(v) is int and 0 < v <= 5000 for v in allocation.values())
            assert tuple(allocation) == tuple(sorted(allocation))
            assert sum(allocation.values()) <= 10000
        counts[group] = counts.get(group, 0) + 1
        sha.update(repr((group, before, tuple(sorted(expected.items())))).encode())

    def invalid(obj):
        for model in profiles:
            try:
                model(obj)
            except ValueError:
                continue
            raise AssertionError("Bad input accepted")
        counts['invalid'] = counts.get('invalid', 0) + 1

    flat = dict.fromkeys(KEYS, bars())
    success('named', flat, {})
    success('named', dict.fromkeys(KEYS, bars(12., 5., 3.)), {})
    success('named', dict.fromkeys(KEYS, bars(2., 0.5, 2.)), {})
    success('named', dict.fromkeys(KEYS, bars(2., 3., 3.)), {})
    success('named', dict.fromkeys(KEYS, bars(2., 4., 3.)), {})
    success('named', dict.fromkeys(KEYS, bars(3., 1., 2.)), {})
    success('named', dict.fromkeys(KEYS, tuple(float(i) for i in range(1,14))),
            {'EEM':4000, 'GLD':1000, 'IEF':1000, 'IWM':4000})
    success('named', dict(flat, SPY=bars(end=2.), EFA=bars(end=3.), EEM=bars(end=2.),
                          IEF=bars(end=2.)), {'EFA':4000, 'IEF':2000, 'SPY':2000})
    success('named', dict(flat, GLD=bars(end=1.25)), {'GLD':5000})
    success('named', dict(flat, SPY=bars(end=math.nextafter(1.,2.))), {'SPY':2000})
    tiny, huge = math.ulp(0.), sys.float_info.max
    success('named', dict(flat, IWM=bars(tiny*2,tiny,huge), SPY=bars(tiny,tiny,huge)),
            {'SPY':4000})
    success('named', dict(flat, EFA=bars(tiny,tiny,4*tiny), EEM=bars(1.,1.,4.)),
            {'EEM':4000})
    # Enumerate the 6 x 6 distinct states in the two equity groups and four defensive states.
    options = ((1.,1.,None,0), (1.,2.,1,2000), (2.,1.,0,2000),
               (2.,2.,0,4000), (2.,3.,1,4000), (3.,2.,0,4000))
    for usa, foreign, use_gold, use_ief in itertools.product(options,options,(False,True),(False,True)):
        expected, history = {}, dict(flat)
        for pair, state in ((('IWM','SPY'),usa),(('EEM','EFA'),foreign)):
            for k, final in zip(pair, state[:2]):
                history[k] = bars(end=final)
            if state[2] is not None:
                expected[pair[state[2]]] = state[3]
        half = (10000 - usa[3] - foreign[3])//2
        for passed, symbol in ((use_gold, 'GLD'),(use_ief,'IEF')):
            if passed:
                history[symbol] = bars(end=1.5)
                expected[symbol] = half
        success('allocation', history, expected)
        scaled = {k:tuple(math.ldexp(n,e) for n in history[k])
                  for k,e in zip(reversed(KEYS), (-1070,-987,-30,1,630,1020))}
        success('scale_and_order', scaled, expected)
        filler = {k:tuple(v if i in (0,9,12) else huge if i%2 else tiny
                            for i,v in enumerate(seq)) for k,seq in history.items()}
        success('unused_valid_months', filler, expected)

    for bad in (None,False,[],{},tuple(flat),dict(flat,extra=bars()),dict(flat, spy=bars())):
        invalid(bad)
    for sym in KEYS:
        invalid({k:v for k,v in flat.items() if k!=sym})
        for wrong in (bars()[:-1], bars()+(1.,), list(bars()), None):
            invalid(dict(flat,**{sym:wrong}))
        for i in range(13):
            for x in (math.inf,-math.inf,math.nan,True,-1.,-0.,0.,None,1,'1'):
                seq = list(bars())
                seq[i] = x
                invalid(dict(flat,**{sym:tuple(seq)}))

    # Twelve successive decisions with linked histories and practically identical trends.
    pair_prices = tuple(float(v) for v in range(101,113))
    other = tuple(math.nextafter(v,math.inf) if j%2 else v for j,v in enumerate(pair_prices))
    tape = {k:(100.,)*12 + (pair_prices if k in ('EEM','IWM') else other if k in ('EFA','SPY')
                           else (100.,)*12) for k in KEYS}
    turnover = []
    previous = None
    for j in range(12):
        series = {k:v[j:j+13] for k,v in tape.items()}
        expected = {'EFA':4000,'SPY':4000} if j%2 else {'IWM':4000,'EEM':4000}
        success('rank_stress',series,expected)
        if previous:
            turnover.append(sum(abs(expected.get(k,0)-previous.get(k,0)) for k in KEYS))
        previous = expected
    assert turnover == [16000]*11
    return dict(operator_rule=PIN,reference_rule=REF,script=digest(Path(__file__).resolve()),
                tests=counts,both_methods_per_input=True,total_cases=sum(counts.values()),
                valid_series_digest=sha.hexdigest(),successive_two_sided_target_change_bp=turnover)


if __name__=='__main__':
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError("Isolated Python 3.12 with -B -I -S required")
    data = run()
    output = HERE/'Checked.json'
    if sys.argv[1:]==['record']:
        with output.open('xb') as f:
            f.write((json.dumps(dict(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                     synthetic=data),indent=2,sort_keys=True)+'\n').encode())
    else:
        assert sys.argv[1:]==[]
    assert json.loads(output.read_bytes())['synthetic']==data
    print('Matched',data['total_cases'],'cases',digest(output))
