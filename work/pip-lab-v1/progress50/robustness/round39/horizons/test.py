from decimal import Decimal as D
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
mod = module_from_spec(spec)
spec.loader.exec_module(mod)


def sale(q=1, close=80, changes=(4, -1, 2, -2)):
    marks = {}
    for h, move in zip(mod.HOURS, changes, strict=True):
        marks[h] = dict(horizon=str(h), raw_exit=str(100 + move), units=str(q), debit=str(100*q),
                        credit=str(q*(100 + move)-1), net=str(q*move-1), gross=str(q*move))
    return dict(units=str(q), debit=str(100*q), c1=str(close), o1="100", marks=marks,
                gross=marks[24]["gross"], net=marks[24]["net"])


def fixture():
    rows = []
    for case in mod.CASES:
        feed, fee = case.split("|")
        for i in range(35):
            common = i < 27
            row = sale() if common else sale(3, 125)
            row.update(window="restart", signal=feed, execution=feed, mode="daily", micro=fee,
                       pair="shared" if common else "unshared", decision=str(i))
            rows.append(row)
    return rows


class Contributions(unittest.TestCase):
    def test_wait_never_booked(self):
        a, b = mod.summarize([sale()]), mod.summarize([sale(close=125)])
        self.assertEqual((a["wait"], b["wait"]), ("20", "-25"))
        self.assertEqual(a["marks"], b["marks"])
        self.assertEqual(a["marks"]["24"]["net"], "-3")

    def test_checkpoints_are_alternatives(self):
        r = mod.summarize([sale()])["marks"]
        self.assertEqual([r[h]["net"] for h in r], ["3", "-2", "1", "-3"])
        self.assertEqual([r[h]["raw_pct"] for h in r], [4, -1, 2, -2])
        self.assertTrue(all(mark["cost"] == "1" for mark in r.values()))

    def test_stop_not_repeated(self):
        r = mod.summarize([sale(changes=(2, -15, -15, -15))])["marks"]
        self.assertEqual([r[h]["net"] for h in r], ["1", "-16", "-16", "-16"])

    def test_equal_votes_even_with_unequal_lots(self):
        r = mod.summarize([sale(), sale(3, 125, (-2, 1, 2, -3))])
        self.assertEqual((r["wait"], r["wait_pct"]), ("-55", 2.5))
        self.assertEqual((r["marks"]["1"]["gross"], r["marks"]["1"]["raw_pct"]), ("-2", 1))

    def test_partition(self):
        r = json.loads(json.dumps(mod.analyze(fixture())))
        self.assertEqual(set(r), set(mod.CASES))
        for case in r.values():
            a, s, u = case["all"], case["shared"], case["unshared"]
            self.assertEqual((a["n"], s["n"], u["n"]), (35, 27, 8))
            self.assertEqual(D(a["wait"]), D(s["wait"]) + D(u["wait"]))
            for h in a["marks"]:
                for k in ("gross", "net", "cost"):
                    self.assertEqual(D(a["marks"][h][k]), D(s["marks"][h][k]) + D(u["marks"][h][k]))

    def test_missing_checkpoint(self):
        r = sale()
        del r["marks"][12]
        with self.assertRaises(ValueError):
            mod.summarize([r])

    def test_duplicate_purchase(self):
        rows = fixture()
        with self.assertRaises(ValueError):
            mod.analyze(rows + [rows[0]])

    def test_bad_final_amount(self):
        with self.assertRaises(ValueError):
            mod.summarize([dict(sale(), net="17")])


if __name__ == "__main__":
    unittest.main()
