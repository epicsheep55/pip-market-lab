"""Reproduce both sealed rules under deterministic invented histories only."""
from fractions import Fraction
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product, permutations
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SEAL = "57c9e1d9616a4989c126f79a240a4a755652f9a2590d634f254909ed1731b949"
TICKERS = ("GLD", "IEF", "SPY")


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def check_pin(path, expected):
    assert digest(path) == expected
    seal = json.loads(path.read_bytes())
    for name, checksum in seal["files"].items():
        assert digest(path.parent / name) == checksum
    return seal


def model(directory):
    spec = spec_from_file_location("model", directory / "rule.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.NAME == "Stability mix" and module.SYMBOLS == TICKERS
    return module


def direct(history):
    # Third calculator for the tests uses rational prices and rational weights.
    risks = {}
    for symbol in TICKERS:
        series = list(map(Fraction, history[symbol]))
        steps = [int(20000 * abs(y-x)/(x+y) + Fraction(1, 2))
                 for x, y in zip(series, series[1:])]
        risks[symbol] = Fraction(1, max(1200, sum(steps)))
    raw = {s: 10000 * risks[s] / sum(risks.values()) for s in TICKERS}
    weight = {s: int(amount) for s, amount in raw.items()}
    by_leftover = sorted(TICKERS, key=lambda s: (weight[s]-raw[s], s))
    for s in by_leftover[:10000-sum(weight.values())]:
        weight[s] += 1
    return {s: min(weight[s], 5000) * (history[s][-1] > history[s][0]) for s in TICKERS}


def jump(size):
    return (float(20000-size),)*12 + (float(20000+size),)


def pack(*values):
    return dict(zip(TICKERS, values, strict=True))


def malformed(good):
    yield None
    yield list(good.items())
    yield {}
    yield {**good, "AAA": good["SPY"]}
    yield {key.lower(): arr for key, arr in good.items()}
    for symbol in TICKERS:
        yield {key: val for key, val in good.items() if key != symbol}
        for arr in (None, 1, [], list(good[symbol]), (), (1.0,)*12, (1.0,)*14):
            yield {**good, symbol: arr}
        for i in range(13):
            for v in (True, 1, 0.0, -0.0, -1.0, float("nan"), math.inf, -math.inf, None, "1.0"):
                arr = list(good[symbol])
                arr[i] = v
                yield {**good, symbol: tuple(arr)}


def regression():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3, 12)
    seal = check_pin(ROOT/"Seal.json", SEAL)
    check_pin(ROOT/"independent/Seal.json", seal["files"]["independent/Seal.json"])
    lead, other = model(ROOT), model(ROOT/"independent")
    stream = sha256()
    counts = {}

    def check(group, example, expected=None):
        snapshot = tuple(example.items())
        x, y = lead.weights(example), other.weights(example)
        assert snapshot == tuple(example.items())
        assert type(x) is type(y) is dict and tuple(x) == tuple(y) == TICKERS
        assert all(type(v) is int and 0 <= v <= 5000 for v in (*x.values(),*y.values()))
        assert sum(x.values()) <= 10000
        assert x == y
        if expected is None:
            expected = direct(example)
        assert expected == x, (group, expected, x)
        counts[group] = counts.get(group, 0) + 1
        stream.update(json.dumps(x, sort_keys=True).encode("ascii"))
        return x

    # Hand-check all three weight caps, tie order, withdrawn allocations and constant histories.
    flat, rising = (1.0,)*13, tuple(float(i) for i in range(1,14))
    falling = rising[::-1]
    low, high = math.ulp(0.0), sys.float_info.max
    up = (low,)*12 + (high,)
    mixed = (low, high)*6 + (low,)
    named = {
        "constant": (pack(flat,flat,flat), (0,0,0)),
        "rising": (pack(rising,rising,rising), (3334,3333,3333)),
        "falling": (pack(falling,falling,falling), (0,0,0)),
        "floor": (pack(jump(1),jump(1199),jump(1200)), (3334,3333,3333)),
        "one_rising": (pack(rising,falling,falling), (3334,0,0)),
        "cap_equal": (pack(jump(1200),jump(2400),jump(2400)), (5000,2500,2500)),
        "cap_excess": (pack(jump(1200),jump(4800),jump(4800)), (5000,1667,1666)),
        "withheld": (pack(jump(-1200),jump(4800),jump(4800)), (0,1667,1666)),
        "extreme": (pack(up,up,up), (3334,3333,3333)),
        "identical_ends": (pack(mixed,mixed,mixed), (0,0,0)),
    }
    examples = {}
    for label, (sample, expected) in named.items():
        for order in permutations(TICKERS):
            actual = check("hand_and_input_order", {s: sample[s] for s in order}, pack(*expected))
        examples[label] = {**actual, "cash":10000-sum(actual.values())}

    for bp in range(20000):
        a,b = float(39999-2*bp),float(40001+2*bp)
        assert lead._move(a,b) == lead._move(b,a) == bp+1
    counts["exact_half_boundaries_each_direction"] = 20000

    # Direct synthetic move levels across both signs, a flat series and the floor boundary.
    candidates = [jump(n) for n in (0,1,1199,1200,1201,2399,2400,4800,6000,19999,
                                      -1,-1199,-1200,-1201,-2399,-2400,-4800,-6000,-19999)]
    for a,b,c in product(candidates, repeat=3):
        check("signed_level_combinations",pack(a,b,c))
    for a,b,c in product((flat,up,up[::-1],mixed,mixed[::-1]),repeat=3):
        check("extreme_floats",pack(a,b,c))

    for k in range(96):
        values = {s:tuple(float(1000 + ((k+17)*(i+3)*(j+7)**2)%919) for i in range(13))
                  for j,s in enumerate(TICKERS)}
        original = check("oscillating", values)
        for shifts in ((-800,0,900),(302,-191,-702),(-472,190,34)):
            scaled = {s:tuple(math.ldexp(a,q) for a in values[s]) for s,q in zip(TICKERS,shifts)}
            check("scale",scaled,original)
    invalid = 0
    for bad in malformed(pack(falling, falling, falling)):
        for mod in lead,other:
            try:
                mod.weights(bad)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid history accepted")
        invalid += 1

    return {"checks":counts,"accepted_histories":sum(v for k,v in counts.items()
            if k!="exact_half_boundaries_each_direction"),"invalid_histories_per_rule":invalid,
            "input_seal":SEAL,"matching_targets":stream.hexdigest(),
            "test_file":digest(Path(__file__).resolve()),"examples":examples,
            "disagreements":0,"market_data":False}


if __name__ == "__main__":
    results = regression()
    payload = (json.dumps(results,sort_keys=True,indent=2)+"\n").encode("ascii")
    path = ROOT/"Comparison.json"
    if sys.argv[1:] == ["save"]:
        with path.open("xb") as f:
            f.write(payload)
    else:
        assert sys.argv[1:] in ([],["trial"])
    if sys.argv[1:] != ["trial"]:
        assert path.read_bytes() == payload
    print(results["accepted_histories"], results["invalid_histories_per_rule"], sha256(payload).hexdigest())
