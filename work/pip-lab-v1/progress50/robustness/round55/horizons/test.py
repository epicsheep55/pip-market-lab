from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def sample():
    start = audit.START["restart"]
    grid = [start + i*6*audit.H for i in range(4)]
    symbols = ["A", "", "B", "C"]
    reviews = [dict(decision=audit.stamp(t), symbol=s, status=status, lag="2")
               for t, s, status in zip(grid, symbols, ("bought", "blank", "busy", "close"))]
    sale = dict(decision=audit.stamp(start), symbol="A", lag="2", reason="stop",
                entry=audit.stamp(start+2*audit.H), exit=audit.stamp(grid[2]))
    known = {(sale["decision"], "A", 2, sale["entry"], sale["exit"], "stop")}
    return grid, symbols, "odd", dict(reviews=reviews, sales=[sale], cash="8", halt=""), known


class Timing(unittest.TestCase):
    def test_control_and_mixed_grids(self):
        cases, paths = {}, {}
        for key in audit.CASES:
            grid = audit.clock(audit.START[key[0]])
            self.assertEqual(len(grid), 1948 if key[0] == "full" else 488)
            reviews = [dict(decision=audit.stamp(t), symbol="", status="blank") for t in grid]
            cases[key] = {lag: dict(reviews=reviews, sales=[]) for lag in (1, 2)}
            for p in audit.POLICIES:
                rr = [dict(row, lag=str(audit.delay(d, p))) for d, row in zip(grid, reviews)]
                paths[(*key, p)] = dict(reviews=rr, sales=[], halt="", cash="8")
        report = json.loads(json.dumps(audit.analyze(cases, paths)))
        self.assertEqual(len(report), 32)
        self.assertTrue(all(not any(r.values()) for r in report.values()))

    def test_day_of_month_resets(self):
        dates = [audit.START["restart"] + i*24*audit.H for i in (29, 30, 31, 32)]
        self.assertEqual([audit.delay(t, "odd") for t in dates], [1, 2, 2, 1])
        self.assertEqual([audit.delay(t, "even") for t in dates], [2, 1, 1, 2])

    def test_blank_priority_and_exit_hour_busy(self):
        self.assertEqual(audit.audit(*sample()), dict(busy=1, late=0, stops=1,
                                                      occupied_hours=11, overlap=0))
        for n, replacement in ((1, "busy"), (2, "bought")):
            args = sample()
            args[3]["reviews"][n]["status"] = replacement
            with self.assertRaises(ValueError):
                audit.audit(*args)

    def test_late_and_occupied_priority(self):
        t = audit.END - 24*audit.H
        self.assertEqual(audit.forced(t, "A", t, 1), "busy")
        self.assertEqual(audit.forced(t, "", t, 1), "blank")
        self.assertEqual(audit.forced(t, "A", None, 1), "late")
        self.assertEqual(audit.forced(audit.END - 26*audit.H, "A", None, 2), "late")
        self.assertIsNone(audit.forced(audit.END - 30*audit.H, "A", None, 2))

    def test_halted_prefix_only(self):
        args = sample()
        path = args[3]
        path.update(halt=path["reviews"][-1]["decision"], cash=None)
        last = path["reviews"].pop()
        self.assertEqual(audit.audit(*args)["stops"], 1)
        path["reviews"].append(dict(last, status="halt"))
        self.assertEqual(audit.audit(*args)["busy"], 1)
        path["reviews"].append(last)
        with self.assertRaises(ValueError):
            audit.audit(*args)

    def test_halt_while_occupied_rejected(self):
        args = sample()
        path = args[3]
        path.update(halt=path["reviews"][2]["decision"], cash=None, reviews=path["reviews"][:2])
        with self.assertRaises(ValueError):
            audit.audit(*args)

    def test_wrong_lag(self):
        args = sample()
        args[3]["sales"][0]["entry"] = "2026-08-01T01:00Z"
        with self.assertRaises(ValueError):
            audit.audit(*args)

    def test_unknown_stop(self):
        args = sample()
        args[-1].clear()
        with self.assertRaises(ValueError):
            audit.audit(*args)

    def test_time_and_immediate_stop_hours(self):
        for reason, length, counted in (("time", 24, 24), ("stop", 0, 1)):
            grid, symbols, policy, path, _ = sample()
            path["reviews"] = path["reviews"][:1]
            sale = path["sales"][0]
            sale.update(reason=reason, exit=audit.stamp(grid[0]+(2+length)*audit.H))
            known = {(sale["decision"], "A", 2, sale["entry"], sale["exit"], reason)}
            r = audit.audit(grid[:1], symbols[:1], policy, path, known)
            self.assertEqual(r["occupied_hours"], counted)

    def test_repeated_sale(self):
        args = sample()
        args[3]["sales"] *= 2
        with self.assertRaises(ValueError):
            audit.audit(*args)


if __name__ == "__main__":
    unittest.main()
