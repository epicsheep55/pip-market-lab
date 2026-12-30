"""Synthetic chart-selection controls, run with Python 3.12 -I -S -B."""
from copy import deepcopy
from decimal import Decimal as D
from hashlib import sha256
import json
from math import gcd, inf, nan, nextafter
from pathlib import Path
from random import Random
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import select

T = 1_700_000_000
BANDS = ((900, 1800), (2700, 3300))
PIN = "6ea5fa1a1af57d538f55d0b1be06246d41f43b4f1d631e655acf6f4773a50b5e"
N = 600


def row(offset=0, price=1, *, cycle=None, age=0, clean=True, pool=("mock",), at=None):
    stamp = T + offset if at is None else at
    return dict(at=stamp, clean=clean, pool=pool, cycle=1 + offset if cycle is None else cycle,
                observed=dict(observed_at=stamp-age, price=price))


def higher(triple):
    return triple is not None and triple[1] * 1000 >= triple[2] * 1007


def constructed(i):
    """Expected result from an independently generated first slot and decimal integer fractions."""
    rng = Random(i)
    lo, hi = BANDS[i % 2]
    start, end = [rng.randrange(1, 40000) * 10.0 ** rng.randint(-120, 100) for _ in range(2)]
    age = rng.choice([0, 0.125, 40, 90, 90.25, -0.5])
    ok = rng.choice([True, True, True, False])
    cycle = rng.choice([0, -1, 1, 5, 10])
    count = rng.randint(0, 9)
    tied = rng.randrange(8) == 0
    gap = rng.randint(lo, hi - 1)
    prefix = [row(-100, clean=False), row(price=start, cycle=100)]
    prefix.extend(row(delta, clean=False) for delta in range(1, count+1))
    candidate = row(gap, end, cycle=100+cycle, age=age, clean=ok)
    seq = prefix + [candidate] + ([row(gap, 1000, cycle=111)] if tied else []) + [row(hi, start*5, cycle=112)]
    expected = None
    if ok and 0 <= age <= 90 and cycle > 0 and not tied:
        a, b = D(str(start)).as_integer_ratio()
        c, d = D(str(end)).as_integer_ratio()
        f = gcd(c*b, d*a)
        expected = (len(prefix), c*b//f, d*a//f)
    return seq, prefix[1], lo, hi, expected


class Cases(unittest.TestCase):
    def test_decision_edges(self):
        for lo, hi in BANDS:
            for edge in (lo, hi):
                point = T + edge
                for at, inside in [(nextafter(point, -inf), edge == hi), (point, True),
                                   (nextafter(point, inf), edge == lo)]:
                    a = row()
                    b = row(edge, price=1.5, at=at)
                    self.assertEqual(select([a, b], a, lo, hi), (1, 3, 2) if inside else None)

    def test_irregular_rows_and_original_index(self):
        for lo, hi in BANDS:
            a = row(price=4)
            rows = [row(-50), a, row(15, -1), row(lo-1, clean=False), row(lo+2, 3), row(hi, 100)]
            self.assertEqual(select(rows, a, lo, hi), (4, 3, 4))
            self.assertIsNone(select(rows[:4], a, lo, hi))
            self.assertIsNone(select([a, row(hi + 1, age=2)], a, lo, hi))

    def test_no_substitution(self):
        for lo, hi in BANDS:
            for first in [row(lo, clean=False), row(lo, cycle=1), row(lo, cycle=0), row(lo, age=91),
                          row(lo, age=-1), row(lo, 0), row(lo, inf), row(lo, True)]:
                a = row()
                self.assertIsNone(select([a, first, row(hi, 3)], a, lo, hi))
            a = row(clean=False)
            self.assertIsNone(select([a, row(lo)], a, lo, hi))

    def test_ties(self):
        for lo, hi in BANDS:
            a = row()
            self.assertIsNone(select([a, row(cycle=2), row(lo)], a, lo, hi))
            self.assertIsNone(select([a, row(lo), row(lo, 2, cycle=5000), row(hi)], a, lo, hi))
            self.assertIsNone(select([a, row(lo), row(lo), row(hi)], a, lo, hi))
            self.assertEqual(select([a, row(lo), row(hi), row(hi)], a, lo, hi), (1, 1, 1))

    def test_marks_and_freshness(self):
        for lo, hi in BANDS:
            for index in (0, 1):
                for key in ("price", "observed_at"):
                    for bad in (True, False, None, "1", 0, -1, inf, -inf, nan):
                        seq = [row(), row(lo)]
                        seq[index]["observed"][key] = bad
                        self.assertIsNone(select(seq, seq[0], lo, hi))
                seq = [row(age=90), row(lo, age=90)]
                self.assertEqual(select(seq, seq[0], lo, hi), (1, 1, 1))
                seq[index]["observed"]["observed_at"] = nextafter(seq[index]["at"]-90, -inf)
                self.assertIsNone(select(seq, seq[0], lo, hi))
                seq[index]["observed"]["observed_at"] = nextafter(seq[index]["at"], inf)
                self.assertIsNone(select(seq, seq[0], lo, hi))

    def test_ratio_and_seven_per_mille(self):
        for base, later, ratio in [(1, 1.007, (1007, 1000)), (0.000001, 1.007e-6, (1007, 1000)),
                                   (1.005, 1.005, (1, 1)), (4, 3, (3, 4)),
                                   (1e-300, 1e300, (10**600, 1)), (1e300, 1e-300, (1, 10**600))]:
            a = row(price=base)
            self.assertEqual(select([a, row(900, later)], a, 900, 1800), (1, *ratio))
        for later, expected in [(nextafter(1.007, -inf), False), (1.007, True), (nextafter(1.007, inf), True)]:
            a = row()
            self.assertEqual(higher(select([a, row(950, later)], a, 900, 1800)), expected)
        self.assertLess((1.007 - 1) * 1000, 7)

    def test_different_pool(self):
        a = row()
        self.assertRaises(ValueError, select, [a, row(920, pool=("other",))], a, 900, 1800)

    def test_one_endpoint_can_be_reused(self):
        a, b = row(price=10), row(80, price=20)
        rows = [a, b, row(1000, 15)]
        self.assertEqual(select(rows, a, 900, 1800), (2, 3, 2))
        self.assertEqual(select(rows, b, 900, 1800), (2, 3, 4))

    def test_chasing_later_gains(self):
        for lo, hi in BANDS:
            a, b, c = row(price=100), row(lo, 99), row(hi, 110)
            self.assertEqual(select([a, b, c], a, lo, hi), (1, 99, 100))
            self.assertTrue(higher(select([a, c], a, lo, hi)))
            b["clean"] = False
            self.assertIsNone(select([a, b, c], a, lo, hi))

    def test_random_indexes_and_rational_reduction(self):
        for i in range(N):
            seq, a, lo, hi, wanted = constructed(i)
            before = deepcopy(seq)
            self.assertEqual(select(seq, a, lo, hi), wanted)
            self.assertEqual(seq, before)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    assert sha256((HERE/"compare.py").read_bytes()).hexdigest() == PIN
    stats = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    if not stats.wasSuccessful():
        sys.exit(1)
    a, b, c = row(price=100), row(900, 99), row(1800, 110)
    actual = select([a, b, c], a, 900, 1800)
    skipped = select([a, c], a, 900, 1800)
    b["clean"] = False
    missing = select([a, b, c], a, 900, 1800)
    checks = {p.name: sha256(p.read_bytes()).hexdigest() for p in [HERE/"compare.py", HERE/"challenge.py", HERE/"Plan.md"]}
    print(json.dumps(dict(code=checks, groups=stats.testsRun, seeded=N, synthetic=True,
                          eligible_in_seeded=sum(constructed(i)[-1] is not None for i in range(N)),
                          selected_ratio=actual[1:], skipped_first_ratio=skipped[1:], dirty_first=missing,
                          python=sys.version.split()[0]), indent=2, sort_keys=True))
