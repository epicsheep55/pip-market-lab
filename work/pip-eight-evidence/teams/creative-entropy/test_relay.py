"""Synthetic gate, chronology, and cost tests plus independent ledger checks."""
import json
import math
import unittest
import relay as r

n = r.n


def bar(c, v=1000):
    return c, c, c, c, v


def history(changes, t=0):
    offset = t - n.S - n.T
    price = 100
    q = {offset: bar(price)}
    for x in changes:
        price *= math.exp(x)
        offset += n.CH
        q[offset] = bar(price)
    return q


class Synthetic(unittest.TestCase):
    def test_effective_counts(self):
        for series, expected in (([0]*12, 0), ([-1]*12, 0), ([0]*11+[1], 1),
                                 ([1]*12, 12), ([1,-1]*6, 6)):
            self.assertAlmostEqual(r.measure(series)["effective"], expected)
        with self.assertRaises(ValueError):
            r.measure([1]*11)

    def test_gates(self):
        examples = [
            ([1]*12, "candidate"),
            ([.01]*11+[1], "concentrated"),
            ([-1]+[.1]*11, "early"),
            ([.1]*6+[-1]+[.1]*5, "late"),
            ([.1]*11+[-.1], "last"),
            ([-.46]+[.1]*5+[-.46]+[.1]*5, "fragile")]
        for changes, expect in examples:
            self.assertEqual(r.decision(history(changes), 0)["reason"], expect)

    def test_only_closed(self):
        q = history([.01]*12)
        before = r.decision(q, 0)
        q.update({0: bar(1), n.S: bar(8), n.T: bar(2000)})
        self.assertEqual(r.decision(q, 0), before)
        q[-n.S] = bar(q[-n.S][3], 500)
        self.assertEqual(r.decision(q, 0)["reason"], "candidate")
        q[-n.S] = bar(q[-n.S][3], 499.99)
        self.assertEqual(r.decision(q, 0)["reason"], "turnover")

    def test_embargo_gap_and_cost(self):
        hi = 2*n.T
        q = {t:bar(100) for t in range(-n.T-n.S, hi, n.S)}
        rows = r.decisions(q, 0, hi)
        self.assertEqual(rows[-1]["signal"], n.T-n.CH)
        self.assertTrue(all(row["reason"] != "candidate" for row in rows))
        base, stress = [n.path(q, [0,n.CH], 0, hi, n.CASES[key])
                        for key in ("primary","stress")]
        self.assertEqual(base["skipped"], {"overlap":1})
        first = base["trades"][0]
        self.assertEqual(first["buy"], n.S)
        self.assertEqual(first["sell"], n.T+n.S)
        self.assertAlmostEqual(first["fee"], .01)
        self.assertLess(stress["net"], base["net"])
        self.assertLess(base["net"], 0)
        del q[-n.S*2]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            r.decisions(q, 0, hi)

    def test_double_touch_and_exact_exit(self):
        hi = 2*n.T
        q = {t:bar(100) for t in range(-n.T-n.S, hi, n.S)}
        q[n.CH-n.S] = 100,125,80,99,1000
        out = n.path(q, [0,n.CH], 0, hi, n.CASES["primary"])
        self.assertEqual(out["trades"][0]["exit"], 80)
        self.assertEqual(out["trades"][0]["sell"], n.CH)
        self.assertEqual(out["skipped"], {"overlap":1})


class Ledgers(unittest.TestCase):
    def test_all(self):
        summary = json.loads((r.HERE/"summary.json").read_bytes())
        self.assertEqual(summary["strategies_tested"], 1)
        self.assertEqual(tuple(summary["periods"]), r.PERIODS)
        for p in r.PERIODS:
            lo, hi = n.bounds(p)
            data = json.loads((r.HERE/("ledger-"+p+".json")).read_bytes())
            self.assertEqual((data["begin"],data["end"]), (lo,hi))
            self.assertEqual([x["signal"] for x in data["decisions"]],
                             list(range(lo,hi-n.T-n.S+1,n.CH)))
            ticks = {x["signal"] for x in data["decisions"] if x["reason"]=="candidate"}
            self.assertEqual(len(ticks), data["candidates"])
            for key, case in data["cases"].items():
                last = lo-1
                profits = []
                for x in case["trades"]:
                    self.assertIn(x["signal"], ticks)
                    self.assertGreater(x["signal"], last)
                    self.assertEqual(x["buy"], x["signal"]+n.S)
                    self.assertLessEqual(x["buy"]+n.T, hi)
                    self.assertTrue(x["buy"] < x["sell"] <= x["buy"]+n.T)
                    last = x["sell"]
                    fee = 50000*(x["entry"]+x["exit"])/n.L
                    self.assertAlmostEqual(fee, x["fee"])
                    pnl = (x["cash_out"]-x["cash_in"])/n.U-fee-x["deposit"]
                    self.assertAlmostEqual(x["net"], pnl)
                    profits.append(pnl)
                self.assertEqual(len(profits)+sum(case["skipped"].values()), len(ticks))
                self.assertAlmostEqual(case["net"], sum(profits))
                self.assertAlmostEqual(case["no_best"], sum(profits)-max(profits,default=0))
                self.assertEqual(case["win"], sum(x>0 for x in profits))
                self.assertEqual(case["n"], len(profits))
            s = summary["periods"][p]
            main, stress = data["cases"]["primary"], data["cases"]["stress"]
            self.assertEqual(s, dict(n=main["n"], wins=main["win"], net=main["net"],
                                     stress=stress["net"], no_best=main["no_best"]))


if __name__ == "__main__":
    unittest.main()
