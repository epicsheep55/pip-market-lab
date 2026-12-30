"""Synthetic oracles for stage_audit. Reads no observations or study modules."""
import unittest
import stage_audit as a


def slots(*gaps):
    return [(i, len(vs), [(f"B{i % 10}", x) for x in vs]) for i, vs in enumerate(gaps)]


class PrimaryAudit(unittest.TestCase):
    def test_stages(self):
        self.assertIsNone(a.summarize_primary(0, [])["mean_pp"])
        rows = slots(*([[3]]*15 + [[-1]]*15 + [[-5]] + [[0]]*28))
        for n in (1, 19, 20, 30, 31, 59):
            d = a.summarize_primary(n, rows[:n])
            self.assertIsNone(d["resampling"])
            self.assertEqual(d["future_starts"], 60-n)
            self.assertEqual(d["empty_starts"], 0)
            self.assertEqual(d["halves"][1]["starts"], max(n-30, 0))
        d = a.summarize_primary(31, rows[:31])
        self.assertEqual([h["mean_pp"] for h in d["halves"]], [1, -5])
        self.assertAlmostEqual(d["mean_pp"], 25/31)
        self.assertAlmostEqual(d["without_best_pp"], 22/30)
        self.assertIsNone(a.summarize_primary(1, rows[:1])["without_best_pp"])

    def test_bad_prefix_and_marks(self):
        for n, rows in [(2, slots([1])), (1, [(1, 1, [])]), (2, [(0, 1, [])]*2),
                        (1, [(0, 0, [("A", 1)])]), (1, slots([0]*10)),
                        (1, slots([True])), (1, slots([float("nan")])),
                        (1, slots([float("inf")])), (1, [(0, 1, [("", 1)])])]:
            with self.assertRaises(ValueError):
                a.summarize_primary(n, rows)
        with self.assertRaises(ValueError):
            a._blocks([None]*59, 3)

    def test_counts_and_deletion(self):
        rows = slots([4], [-1,-1,-1,None], [None,None], [], [2,None])
        rows[3] = (3, 3, [])
        d = a.summarize_primary(5, rows)
        keys = ("offers", "qualified", "priced", "missing", "empty_starts")
        self.assertEqual([d[k] for k in keys], [12,9,5,4,2])
        self.assertAlmostEqual(d["mean_pp"], 5/3)
        self.assertEqual(d["without_best_pp"], .5)
        d = a.summarize_primary(5, slots([5,5,None], [-4], [5], [], [None]))
        self.assertEqual(d["deleted_start_means_pp"], [.5,5,.5,2,2])
        self.assertEqual(d["best_slot"], 0)
        self.assertIsNone(a.summarize_primary(2, slots([], [None]))["without_best_pp"])

    def test_base_exclusions(self):
        rows = [(0,2,[("A",8),("B",-2)]), (1,1,[("A",8)]),
                (2,2,[("B",2),("C",-2)]), (3,1,[("D",None)])]
        d = a.summarize_primary(4, rows)
        self.assertEqual(d["priced_bases"], ["A","B","C"])
        self.assertEqual(d["without_base_pp"], {"A":-1,"B":14/3,"C":13/3})
        self.assertEqual(d["without_best_pp"], 1.5)
        nine = [(i,1,[(f"B{i%9}",1)]) for i in range(20)] + [(20,1,[("B10",None)])]
        self.assertEqual(len(a.summarize_primary(21, nine)["priced_bases"]), 9)

    def test_gap(self):
        for stress, paired, cash in [(False,-.998,-.699),(True,-.995,-.9975)]:
            legs = [((98,100),(102,100)), ((101,100),(99,100))]
            self.assertAlmostEqual(a._mean(a.gap_pp(f,p,stress=stress) for f,p in legs), paired)
            self.assertAlmostEqual(a._mean(a.gap_pp(f,cash=True,stress=stress) for f,p in legs), cash)
        self.assertIsNone(a.gap_pp((99,100), None))
        with self.assertRaises(ValueError):
            a.gap_pp((99,0), cash=True)

    def test_wrap_and_empty_mass(self):
        grid = [3, -3, -4] + [None]*56 + [6]
        for length, total, freq, wanted in [(3,6,3,-1/5),(6,2,4,-5/6)]:
            blocks = a._blocks(grid, length)
            self.assertEqual(blocks[59], (total, freq))
            self.assertAlmostEqual(a._draw(blocks, [59,1]+[20]*(60//length-2)), wanted)
            self.assertIsNone(a._draw(blocks, [20]*(60//length)))
            for series, count in [([1]+[None]*59,60-length), ([1]*20+[None]*40,41-length),
                                  ([1,None,None]*20,0)]:
                self.assertEqual(sum(k == 0 for _, k in a._blocks(series, length)), count)
            self.assertEqual(set(a._blocks([3,-6,3]*20, length)), {(0, length)})

    def test_boundaries(self):
        draws = [i/1000 for i in range(10_000)]
        for n, priced, names, usable in [(59,20,10,10000), (60,19,11,10000),
                                        (60,20,9,10000), (60,20,10,9899)]:
            self.assertIsNone(a._range(n,priced,names,draws[:usable]))
        for size, lo, hi in [(9900,.247475,9.651525),(10000,.249975,9.749025)]:
            actual = a._range(60,20,10,draws[:size])
            self.assertAlmostEqual(actual[0], lo)
            self.assertAlmostEqual(actual[1], hi)

    def test_severe_dropout(self):
        x = .99790021
        rows = [(i,9,[(f"B{9*((i//2)%2)+j}", None if i%2 else x) for j in range(9)])
                for i in range(60)]
        d = a.summarize_primary(60, rows)
        self.assertEqual((d["qualified"], d["priced"], len(d["priced_bases"])), (540,270,18))
        self.assertEqual([h["empty_starts"] for h in d["halves"]], [15,15])
        self.assertAlmostEqual(d["mean_pp"], x)
        s = d["sensitivity"]
        self.assertEqual(s["missing_weight"], .5)
        self.assertAlmostEqual(s["known_pp"], x/2)
        self.assertAlmostEqual(s["tipping_pp"], -x)
        self.assertAlmostEqual(s["known_pp"] + s["missing_weight"]*(-x), 0)
        for block in d["resampling"].values():
            self.assertEqual(block["usable"], 10_000)
            self.assertEqual(block["empty_draws"], 0)
            for bound in block["central95_pp"]:
                self.assertAlmostEqual(bound, x)

    def test_concentrated(self):
        d = a.summarize_primary(60, slots([60], *([[0]]*59)))
        self.assertEqual((d["mean_pp"], d["without_best_pp"]), (1,0))
        for b in d["resampling"].values():
            self.assertEqual(b["central95_pp"], [0,3])

    def test_sparse(self):
        d = a.summarize_primary(60, slots([1], *([[None]]*59)))
        for length, b in d["resampling"].items():
            self.assertAlmostEqual(b["exact_empty_probability"], (1-length/60)**(60//length))
            self.assertEqual(b["usable"] + b["empty_draws"], 10_000)
            self.assertTrue(6000 < b["usable"] < 7000)
            self.assertIsNone(b["central95_pp"])


if __name__ == "__main__":
    unittest.main()
