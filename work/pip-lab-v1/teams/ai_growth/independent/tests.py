"""Invented observations only, never an archive or a market interface."""
import itertools
import json
import math
from fractions import Fraction
from pathlib import Path
import sys


def require(ok, failure):
    if not ok:
        raise AssertionError(failure)


KEYS = ("GOOGL", "NVDA", "SPY")
TINY = math.ulp(0.)
HUGE = sys.float_info.max
AROUND = math.nextafter(1., 2.)
MAX_DOWN = math.nextafter(HUGE, 0.)


def make(*pairs):
    return {key: (first,) + (2.,) * 11 + (last,)
            for key, (first, last) in zip(KEYS, pairs, strict=True)}


def oracle(h):
    ratios = {a: Fraction(v[-1]) / Fraction(v[0]) - 1 for a, v in h.items()}
    w = {sym: 1000 for sym in KEYS[:2] if ratios[sym] > 0 and ratios[sym] > ratios["SPY"]}
    w["SPY"] = 10000 - sum(w.values())
    return w


class ExtraDict(dict): pass
class ExtraTuple(tuple): pass
class ExtraNumber(float): pass
class ExtraKey(str): pass


def exercise(method):
    count = {}

    def accept(section, h, expected=None):
        if expected is None:
            expected = oracle(h)
        require(expected == oracle(h), "hand case disagrees with oracle")
        before = list(h.items())
        answer = method(h)
        require(type(answer) is dict and answer == expected, "weight mismatch")
        require(all(type(k) is str and type(x) is int and 0 < x <= 10000 for k, x in answer.items()), "type")
        require(sum(answer.values()) == 10000, "weight sum")
        answer.clear()
        require(method(h) == expected, "output alias")
        require(before == list(h.items()), "input mutation")
        count[section] = count.get(section, 0) + 1

    def reject(section, h):
        try:
            method(h)
        except ValueError:
            count[section] = count.get(section, 0) + 1
        else:
            raise AssertionError("invalid input accepted")

    flat = 1., 1.
    rise = 1., 2.
    fall = 2., 1.
    slow = 3., 4.
    slower = 4., 5.
    plateau = make(flat, flat, flat)
    index = {"SPY": 10000}
    both = {"SPY": 8000, "GOOGL": 1000, "NVDA": 1000}
    class_a = {"SPY": 9000, "GOOGL": 1000}
    chip = {"SPY": 9000, "NVDA": 1000}
    cases = [
        (plateau, index),
        (make(rise, rise, rise), index),
        (make(fall, fall, fall), index),
        (make(flat, fall, fall), index),
        (make(fall, flat, (8., 1.)), index),
        (make(rise, rise, slow), both),
        (make(slow, slower, flat), both),
        (make(slow, slower, slow), index),
        (make(rise, slower, slow), class_a),
        (make(flat, rise, slow), chip),
        (make(rise, (3., 6.), (10., 20.)), index),
        (make((1., AROUND), flat, flat), class_a),
        (make((TINY, HUGE), (TINY, MAX_DOWN), (TINY, MAX_DOWN)), class_a),
        (make((HUGE, TINY), (MAX_DOWN, TINY), (HUGE, TINY)), index),
        (make((TINY, 2*TINY), (TINY, 3*TINY), (TINY, 2*TINY)), chip),
        (make((MAX_DOWN, HUGE), rise, flat), both),
    ]
    for h, expected in cases:
        accept("hand", h, expected)
        for keys in itertools.permutations(KEYS):
            accept("permutation", {s: h[s] for s in keys}, expected)
        for x in (TINY, 1., HUGE):
            accept("interior", {s: (v[0],) + (x,)*11 + (v[-1],) for s, v in h.items()}, expected)

    pairs = [flat, fall, rise, slow, slower, (1., AROUND), (AROUND, 1.),
             (TINY, HUGE), (TINY, MAX_DOWN), (HUGE, TINY), (TINY, 2*TINY),
             (TINY, 3*TINY), (MAX_DOWN, HUGE), (HUGE, MAX_DOWN), (TINY, TINY), (HUGE, HUGE)]
    for choices in itertools.product(pairs, repeat=3):
        accept("grid", make(*choices))

    for p in itertools.product([flat, rise, fall, slow], repeat=3):
        expected = oracle(make(*p))
        for scale in itertools.product((-1000, 0, 1000), repeat=3):
            adjusted = [tuple(math.ldexp(x, power) for x in pair)
                        for pair, power in zip(p, scale, strict=True)]
            accept("scale", make(*adjusted), expected)

    for h in (None, [], tuple(plateau.items()), ExtraDict(plateau), {}, {**plateau, "AMD": plateau["SPY"]}):
        reject("container", h)

    for key in KEYS:
        rest = {a: v for a, v in plateau.items() if a != key}
        reject("key", rest)
        for wrong in (key.lower(), key + " ", ExtraKey(key), None, 0, "GOOG"):
            reject("key", {**rest, wrong: plateau[key]})
        for bad in (None, [], list(plateau[key]), ExtraTuple(plateau[key]), "x"*13, (1.,)*12, (1.,)*14):
            reject("series", {**rest, key: bad})
        for i in range(13):
            for x in (float("nan"), float("inf"), -float("inf"), -1., -TINY, -0., 0., False, True,
                      None, "1.", 1, ExtraNumber(1.), Fraction(1), [], 1+0j):
                reject("cell", {**rest, key: (1.,)*i+(x,)+(1.,)*(12-i)})
    count["cases"] = sum(count.values())
    return count


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.isolated and
            sys.flags.no_site and __debug__, "use Python 3.12 -B -I -S")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rule
    require(rule.SYMBOLS == KEYS and rule.NAME == "Company strength", "identity")
    print(json.dumps(exercise(rule.weights), sort_keys=True))
