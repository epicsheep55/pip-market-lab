"""Deterministic tests with invented prices only."""
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild2 import Account, plan_sales, plan_buys, replay, truncate, TARGET, LOCK, ZERO
from history import write, sha, ROOT


class Example:
    def __init__(self):
        self.months = ["2016-01", "2016-02", "2016-03"]
        self.calendar = {m:[f"{m}-0{i}" for i in range(1,6)] for m in self.months}
        self.marks = ["2015-12-31"] + [days[-1] for days in self.calendar.values()]
        self.main = {d: {"QQQ":D(1) if d < self.marks[1] else D(5)}
            for d in [self.marks[0]] + sum(self.calendar.values(), [])}
        self.shock = {d:{"QQQ":D(".9")*r["QQQ"]} for d,r in self.main.items()}

    def target(self, *ignore):
        return {"QQQ":D(1)}


def run(policy="lock", scenario="normal", x=None):
    return replay(x or Example(), "qqq", "standard", policy, scenario, "2016-01")


class Test(unittest.TestCase):
    def test_trigger_does_not_pay(self):
        h, events = run()
        self.assertGreater(h[0]["closing"], 160000)
        self.assertEqual([r["active"] for r in h], [0,1,1])
        self.assertEqual([r["paid"] for r in h], [0,4000,4000])
        self.assertEqual([r["protected"] for r in h], [0,80000,80000])
        self.assertTrue(all(e["signal"] < e["day"] for e in events))
        self.assertTrue(all(e["settled"] > e["day"] for e in events if e["side"]=="sell"))

    def test_late_first_lock(self):
        h, events = run(scenario="late")
        self.assertEqual(h[1]["paid"], 0)
        self.assertEqual(h[1]["protected"], 80000)
        self.assertEqual(events[1]["settled"], "2016-02-05")

    def test_gap_does_not_change_units(self):
        h, orders = run("soft")
        z, shock_orders = run("soft","gap")
        self.assertEqual(orders[1]["units"], shock_orders[1]["units"])
        self.assertLess(z[1]["paid"], 4000)
        self.assertGreater(z[1]["paid"], 3500)
        self.assertEqual(h[1]["paid"], 4000)

    def test_no_advance_against_lock(self):
        x = Example()
        for d in x.main:
            if d >= "2016-02":
                x.main[d]["QQQ"] = D(1)
        h, events = run(x=x)
        self.assertTrue(0<h[-1]["protected"]<80000)
        self.assertEqual(len(events), 2)
        self.assertEqual(h[-1]["closing"], h[-1]["protected"])
        self.assertEqual(sum(r["paid"] for r in h), 0)

    def test_no_fill_on_missing_quote(self):
        x = Example()
        del x.main["2016-02-01"]["QQQ"]
        with self.assertRaises(KeyError):
            run(x=x)

    def test_hard_reserve_has_opportunity_cost(self):
        h, _ = run("lock_keep")
        n, _ = run("retain")
        self.assertEqual(h[1]["protected"], 80000)
        self.assertLess(h[1]["closing"], n[1]["closing"])
        self.assertFalse(any(r["active"] for r in h))

    def test_threshold_cap(self):
        x = Example()
        for d in ["2016-02-04","2016-02-05"]:
            x.main[d]["QQQ"] = D(2)
        h, _ = run("soft", x=x)
        self.assertGreater(h[1]["paid"], 0)
        self.assertLess(h[1]["paid"], 4000)
        self.assertLess(h[1]["closing"]-80000, D(".01"))
        self.assertGreaterEqual(h[1]["closing"], 80000)

    def test_minimum_new_ticket(self):
        x = Example()
        a = Account(D(".0005"), x.main)
        a.buy("QQQ", D(100), "2015-12-31", "2016-01-01")
        sale = plan_sales(a, "2016-01-02", None, False, a.available+D(".05"))
        self.assertEqual(sale["QQQ"], 25)
        self.assertEqual(plan_buys(a, "2016-01-02", {"QQQ": D(1)}, a.available, False), {})


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Test)
    names = [case._testMethodName for case in suite]
    done = unittest.TextTestRunner(verbosity=2).run(suite)
    assert done.wasSuccessful()
    print(write("Synthetic2.json", dict(passed=names, file=sha(ROOT/"synthetic2.py"), seal=sha(ROOT/"Seal2.json"))))
