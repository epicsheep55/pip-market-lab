"""PIP-290 invented inputs only. Run with Python 3.12 -B -I -S."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from random import Random
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check

COUNTS = dict(pairs=0, comparisons=0, subsets=0)


def row(i, **changes):
    base = dict(page=0, id=str(i), rank=i, symbol=f"TEST{i}", slug=f"test{i}",
                price="100", cap="100000000", volume="10000000", h="1", d="1",
                w="1", active=True)
    return base | changes


def visit(rows, status="complete"):
    return dict(rows=rows, status=status)


class Cases(unittest.TestCase):
    def test_eligibility(self):
        # All three comparisons use the same full-visit identity filter.
        openings = [row(2, rank=100, h="5", d="15", w="60"),
                    row(10, rank=101, h="0.00001", d="0.25", w="0.00002")]
        failing = [
            {"h": "0"}, {"h": "5.00001"}, {"d": "0.24999"}, {"d": "15.01"},
            {"w": "-1"}, {"w": "60.01"}, {"w": "0"}, {"volume": "9999999.99999"},
            {"cap": "99999999.99999"}, {"active": False}, {"price": "0"},
            {"price": "-1"}, {"price": None}, {"cap": None}, {"volume": None},
            {"w": None}, {"h": None}, {"d": None}, {"symbol": None},
            {"slug": None}, {"rank": None}, {"id": None},
        ]
        openings.extend(row(i, **c) for i, c in enumerate(failing, 20))
        openings.extend([row(50), row(50, rank=51), row(52), row(53, rank=52, id=None),
                         row(54), row(55, symbol="TEST54", active=False)])
        # At exit, changed depth, movement or rank cannot disqualify the same ID.
        exits = [row(10, rank=1, h=None, d=None, volume=None, cap=None, w=None),
                 row(2, rank=500, volume="0", cap="0", w="-10")]
        actual = check.pair(visit(openings), visit(exits))
        self.assertEqual(actual["core"]["eligible"], ("2",))
        self.assertEqual(actual["broad"]["eligible"], ("2", "10"))
        self.assertEqual(actual["matched"]["eligible"], ("2", "10"))
        self.assertEqual(actual["matched"]["selected"], ("2",))
        for case in actual.values():
            self.assertEqual(case["state"], "observed")
            self.assertEqual(set(case["status"].values()), {"matched"})
            self.assertEqual(set(case["ratios"].values()), {F(1)})

    def test_all_exit_failures(self):
        openings = [row(i) for i in range(1, 13)]
        exits = [row(1), row(2, slug="different"), row(3, symbol="DIFFERENT"),
                 row(4, price="0"), row(5, price=None), row(6, active=False),
                 row(7, rank=None), row(8), row(8, rank=18), row(9),
                 row(19, symbol="TEST9", active=False), row(10), row(20, rank=10),
                 row(11, slug=None), row(21, symbol="TEST12", slug="test12")]
        expected = {"1": "matched", "2": "changed", "3": "changed"}
        expected.update({str(i): "missing" for i in range(4, 13)})
        for case in check.pair(visit(openings), visit(exits)).values():
            self.assertEqual(case["state"], "incomplete")
            self.assertEqual(case["status"], expected)
            self.assertEqual(case["ratios"], {"1": F(1)})
            for fee in case["fees"].values():
                self.assertTrue(all(v is None for v in fee.values()))

    def test_unselected_missing_and_zero_k(self):
        left = visit([row(i) for i in range(1, 6)] + [row(101)])
        right = visit([row(i) for i in range(1, 6)])
        actual = check.pair(left, right)
        self.assertEqual(actual["core"]["state"], "observed")
        for mode in ("broad", "matched"):
            case = actual[mode]
            self.assertEqual(case["state"], "incomplete")
            self.assertEqual(case["fees"][20]["ranked"], -F(6200, 501))
            self.assertIsNone(case["fees"][20]["uniform"])
            self.assertIsNone(case["fees"][50]["cash_net"])
        actual = check.pair(visit([row(101)]), right)
        self.assertEqual(actual["core"]["state"], "idle")
        self.assertEqual(actual["matched"]["state"], "incomplete")
        self.assertEqual(actual["matched"]["fees"][50]["ranked"], F(0))
        self.assertIsNone(actual["matched"]["fees"][50]["forced_net"])
        actual = check.pair(visit([row(101)]), visit([row(101)]))
        self.assertEqual(actual["matched"]["state"], "idle")
        self.assertEqual(actual["matched"]["fees"][50]["uniform"], F(0))
        self.assertEqual(actual["broad"]["state"], "observed")

    def test_unknown_is_not_idle(self):
        left = visit([row(101)])
        for gap in (None, visit([row(101)], "unknown")):
            for a, b in ((gap, left), (left, gap), (gap, gap)):
                actual = check.pair(a, b)
                for case in actual.values():
                    self.assertEqual(case["state"], "unknown")
                    self.assertFalse(case["ratios"])
                    for fee in case["fees"].values():
                        self.assertTrue(all(v is None for v in fee.values()))
                self.assertEqual(actual["broad"]["status"],
                                 {"101": "unknown"} if a is left else {})
        for case in check.pair(visit([]), visit([])).values():
            self.assertEqual(case["state"], "idle")
            self.assertEqual(case["fees"][20],
                             dict(ranked=F(), uniform=F(), forced=(), cash=(),
                                  forced_net=F(), cash_net=F()))

    def test_break_even_and_ties(self):
        opening = visit([row(2, price="499"), row(10, price="199"),
                         row(101, price="998", volume="10000001")])
        closing = visit([row(2, price="501"), row(10, price="201"),
                         row(101, price="1002")])
        actual = check.pair(opening, closing)
        self.assertEqual(actual["broad"]["selected"], ("101", "2", "10"))
        self.assertEqual(actual["broad"]["fees"][20]["forced"], ("10", "2", "101"))
        self.assertEqual(actual["broad"]["fees"][20]["cash"], ("10",))
        self.assertEqual(actual["broad"]["fees"][50]["cash"], ())
        self.assertEqual(actual["matched"]["fees"][20]["forced"], ("10", "2"))
        self.assertEqual(actual["core"]["fees"][50]["cash_net"], F(0))
        self.assertLess(actual["broad"]["fees"][50]["forced_net"], 0)
        self.assertEqual(check.rate(F(0), 0), None)
        self.assertEqual(check.rate(F(501, 499), 1), 20)
        self.assertEqual(check.rate(F(201, 199), 1), 50)
        self.assertEqual(check.rate(F(2), 2), 0)
        self.assertEqual(check.rate(F(3, 2), 2), -F(10000, 7))
        ratios = [F(1), F(17, 16), F(99, 100)]
        charge = check.rate(sum(ratios), len(ratios)) / 10000
        self.assertEqual(sum(r * 620 * (1 - charge) / (1 + charge) for r in ratios),
                         len(ratios) * 620)

    def test_leave_aggregates_across_slots(self):
        rows = [{"10": F(9), "2": F(1), "12": F(19)}, {},
                {"10": F(-3), "2": F(5), "12": F(-23)}]
        self.assertEqual(check.leave(rows), ("2", F(2)))
        self.assertEqual(check.leave([{"1": F(-3), "4": F(0)}]), (None, F(-3)))
        self.assertEqual(check.leave([]), (None, F(0)))

    def test_more_names_can_lose_when_extra_tickets_are_required(self):
        starts = [row(1, w="2"), row(101, w="5")]
        ends = [row(1, price="102"), row(101, price="95")]
        for bps in (20, 50):
            actual = check.pair(visit(starts), visit(ends))
            core, matched, broad = [actual[m]["fees"][bps]
                                    for m in ("core", "matched", "broad")]
            self.assertGreater(core["ranked"], 0)
            self.assertLess(matched["ranked"], 0)
            self.assertLess(broad["forced_net"], 0)
            self.assertEqual(core["forced_net"], matched["forced_net"])
            self.assertEqual(core["cash_net"], broad["cash_net"])
            self.assertGreater(matched["forced_net"], matched["uniform"])
        # A second counterexample. The wider perfect ranking strictly gains
        # even though the pre-existing ranking selects the same name as before.
        starts = [row(1, w="5"), row(101, w="2")]
        ends = [row(1, price="95"), row(101, price="102")]
        actual = check.pair(visit(starts), visit(ends))
        core, matched = [actual[m]["fees"][50] for m in ("core", "matched")]
        self.assertEqual(matched["ranked"], core["ranked"])
        self.assertGreater(matched["cash_net"], core["cash_net"])
        self.assertLess(matched["ranked"], 0)

    def test_catalog_scale(self):
        entries = [row(i, page=(i - 1) // 100, price="0.000001")
                   for i in range(1, 2001)]
        exits = [dict(r, price="0.00000102" if r["rank"] > 100 else "0.000001")
                 for r in reversed(entries)]
        cases = check.pair(visit(entries), visit(exits))
        self.assertEqual(len(cases["broad"]["eligible"]), 2000)
        self.assertEqual(len(cases["core"]["eligible"]), 100)
        self.assertEqual(cases["broad"]["selected"], ("1", "2", "3", "4", "5"))
        for bps in (20, 50):
            broad = cases["broad"]["fees"][bps]
            core = cases["core"]["fees"][bps]
            self.assertEqual(broad["cash"], ("101", "102", "103", "104", "105"))
            self.assertEqual(core["cash"], ())
            self.assertEqual(broad["ranked"], core["ranked"])
            self.assertGreater(broad["cash_net"], 0)
            self.assertLess(broad["ranked"], 0)
            self.assertEqual(broad["uniform"],
                             (19 * broad["cash_net"] + broad["ranked"]) / 20)

    def test_all_subsets(self):
        # Different implementation for the benchmark. Enumerate every permitted basket.
        rnd = Random(290)
        for n in range(10):
            for m in range(n + 1):
                ids = list(range(1, m + 1)) + list(range(101, 101 + n - m))
                for _ in range(4):
                    starts, ends, factors, scores = [], [], {}, {}
                    for code in ids:
                        h, d, w = rnd.randint(1, 5), rnd.randint(1, 15), rnd.randint(1, 60)
                        volume = rnd.randint(10, 14) * 10**6
                        source = rnd.choice([199, 499, 1000])
                        exit_ = source + rnd.choice([-9, -2, 0, 2, 2, 4, 10, 22])
                        starts.append(row(code, h=str(h), d=str(d), w=str(w),
                                          volume=str(volume), price=str(source)))
                        ends.append(row(code, price=str(exit_)))
                        factors[str(code)] = F(exit_, source)
                        scores[str(code)] = (-min(168*h, 7*d, w), -volume, code)
                    rnd.shuffle(starts)
                    rnd.shuffle(ends)
                    actual = check.pair(visit(starts), visit(ends))
                    COUNTS["pairs"] += 1
                    for mode in ("core", "broad", "matched"):
                        universe = tuple(map(str, ids[:m] if mode == "core" else ids))
                        k = min(5, n if mode == "broad" else m)
                        case = actual[mode]
                        self.assertEqual(case["eligible"], universe)
                        self.assertEqual(case["k"], k)
                        self.assertEqual(case["state"], "observed" if k else "idle")
                        self.assertEqual(case["ratios"], {i: factors[i] for i in universe})
                        selected = tuple(sorted(universe, key=scores.get)[:k])
                        self.assertEqual(case["selected"], selected)
                        for bps in (20, 50):
                            leg = {i: 620 * (factors[i] * F(10000 - bps, 10000 + bps) - 1)
                                   for i in universe}

                            def basket(names):
                                return sum((leg[i] for i in names), F())

                            totals = [[basket(c) for c in combinations(universe, size)]
                                      for size in range(k + 1)]
                            f = case["fees"][bps]
                            self.assertEqual(f["ranked"], basket(selected))
                            self.assertEqual(f["forced_net"], max(totals[k]))
                            self.assertEqual(f["cash_net"], max(max(row_) for row_ in totals))
                            self.assertEqual(f["uniform"], sum(totals[k]) / len(totals[k]))
                            self.assertEqual(basket(f["forced"]), f["forced_net"])
                            self.assertEqual(basket(f["cash"]), f["cash_net"])
                            self.assertEqual(len(set(f["forced"])), k)
                            self.assertTrue(all(leg[i] > 0 for i in f["cash"]))
                            COUNTS["comparisons"] += 1
                            COUNTS["subsets"] += sum(map(len, totals))


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12.")
    result = unittest.main(exit=False, verbosity=2, testRunner=unittest.TextTestRunner(
        stream=sys.stdout, verbosity=2))
    if not result.result.wasSuccessful():
        raise SystemExit(1)
    print("All inputs invented.", COUNTS)
    print("Python", sys.version.split()[0])
    for name in ("check.py", "tests.py"):
        print(name, sha256((HERE / name).read_bytes()).hexdigest())
