"""Exercise exclusion combinations on invented features only. Python 3.12 -B."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
assert sha256((HERE / "selector.py").read_bytes()).hexdigest() == (
    "be9c640c387dc2efd62d4ad09cacfb33bf9a969fe06e61fb0a0463234391450d")
sys.path.insert(0, str(HERE))
from selector import choose, order


def panels():
    # Scores, day signs and eligibility are deliberately separate.
    yield "all up", [(0.1, x, 0.9, 1.) for x in (.2, .6, .3, .6, .4, .7, .1)], "FBDECAG"
    yield "all down", [(-.1, -.2, .1, z) for z in (-2., -3., -5., -4., -2., -3., -2.)], "CDBFAEG"
    up, down, flat = (.1, .2, .7, 1.), (-.1, -.2, .1, -3.), (0., 0., .5, 0.)
    faded = (-.1, .4, .2, -2.)
    yield "five advancing", [faded, up, up, faded, up, down, down], "BCE"
    yield "two advancing", [up, faded, flat, down, flat, flat, down], "DGB"
    yield "four advancing", [up] * 4 + [down] * 3, ""
    yield "three advancing", [up] * 3 + [down] * 4, ""
    yield "no positive six-hour move", [faded] * 7, ""
    yield "no qualifying fall", [flat] * 7, ""


def check():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    names = tuple("ABCDEFG")
    checked = 0
    for label, vectors, expected in panels():
        rows = dict(reversed(list(zip(names, vectors, strict=True))))
        original = tuple(rows.items())
        ranked = order(rows)
        assert ranked == tuple(expected) and tuple(rows.items()) == original, label
        for flags in product((0, 1), repeat=7):
            blocked = {s for s, flag in zip(names, flags, strict=True) if flag}
            for last in (None, *names):
                before = blocked.copy()
                candidates = set(expected).difference(blocked, {last})
                wanted = min(candidates, key=expected.index, default=None)
                assert choose(ranked, blocked, last) == wanted, (label, flags, last)
                assert blocked == before
                checked += 1
    assert checked == 8192
    print("Eight orders and", checked, "exclusion decisions matched.")


if __name__ == "__main__":
    check()
