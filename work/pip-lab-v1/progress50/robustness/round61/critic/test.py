"""PIP-430 read-only tests, using Python 3.12 -B -I -S."""
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import unittest


M = run_path(str(Path(__file__).with_name("module.py")))
OLD = M["library"]()
RULE = {k:F(v) for k,v in dict(minimum=".001", maximum=100, step=".001",
                                 tick=".01", quote_min=".1", min_funds=".1", quote_max=100).items()}


def bar(o=100, l=100, c=100):
    return F(o), F(l), F(c)


def replay(changes=None, nominees=(0,), end=74, micro="0"):
    picks = {d: "X" if d in nominees else "" for d in range(0, end, 6)}
    tape = {("X", h): bar() for h in range(-1, end)}
    for h, quotes in (changes or {}).items():
        if quotes is None:
            del tape["X", h]
        else:
            tape["X", h] = quotes
    return M["replay"](OLD, {"X":RULE}, picks, tape, 0, end, micro)


class Synthetic(unittest.TestCase):
    def test_occupancy_and_priority(self):
        path = replay({6:bar(100, 80, 100)}, nominees=(0, 6, 12, 90), end=96)
        self.assertEqual([r["status"] for r in path["reviews"] if r["symbol"]],
                         ["bought", "busy", "bought", "late"])
        self.assertEqual(path["reviews"][3]["status"], "blank")
        self.assertEqual([s["exit"] for s in path["sales"]], [OLD["iso"](h) for h in (6,85)])
        self.assertEqual(replay({-1:None}, end=73)["reviews"][0]["status"], "late")

    def test_separate_gates_and_costs(self):
        self.assertEqual(replay({-1:bar(100,100,350), 1:None})["reviews"][0]["status"], "close")
        self.assertEqual(replay({1:bar(350,350,350)})["reviews"][0]["status"], "open")
        self.assertEqual(F(replay({1:bar(120,120,120)})["sales"][0]["units"]), F(".005"))
        self.assertEqual(F(replay()["cash"])-F(replay(micro="200")["cash"]), F(".0004"))

    def test_stop_boundary_and_expiry(self):
        for hour in (1, 72):
            s, = replay({hour:bar(100, "85.085", 100), hour+1:None})["sales"]
            self.assertEqual((s["reason"], s["exit"], s["sell"]), ("stop", OLD["iso"](hour), "84.99"))
        self.assertEqual(replay({72:bar(80, 75, 80)})["sales"][0]["sell"], "79.92")
        self.assertEqual(replay({72:bar(100,"85.085000000000001",100)}), replay())
        self.assertEqual(replay({73:bar(100, 70, 70)}), replay())

    def test_missing_invalid_marks_and_unsettled_principal(self):
        for h, obs in ((-1,None), (1,None), (2,None), (72, None), (73,None),
                       (40,bar(100,100,20000)), (73,bar(".01",".01",".01"))):
            with self.assertRaises(OLD["Withheld"]) as ctx:
                replay({h:obs})
            self.assertEqual(ctx.exception.debit, F(".6012006") if h > 1 else 0)

    def test_diagonal_challenge(self):
        path = replay()
        account = dict(cash=path["cash"], sales="1", problem="", unresolved="0", missing="0",
                       outstanding_debit="0", remaining_cash=path["cash"])
        original = dict(Accounts=[account], Reviews=path["reviews"], Sales=path["sales"])
        M["reconcile"]("test", path, original)
        # The original all-zero mutation left gross unchanged on this flat tape.
        self.assertEqual(F(path["sales"][0]["gross"]), 0)
        M["reconcile"]("test", path, {**original, "Sales":[{**path["sales"][0],"gross":"0"}]})
        for column in M["SALE"]:
            replacement = "1" if column == "gross" else "0"
            altered = {**path["sales"][0], column:replacement}
            with self.subTest(column=column), self.assertRaises(ValueError):
                M["reconcile"]("test", path, {**original,"Sales":[altered]})
        with self.assertRaises(ValueError):
            M["reconcile"]("test", path, {**original,"Reviews":path["reviews"][1:]})

    def test_reject_incomplete_or_duplicate_extension(self):
        row = dict(feed="kucoin", hour="t", symbol="X", open="100", low="99", close="101")
        for rows in ([], [row, row], [{**row,"feed":"binance"}], [{**row,"low":"101"}]):
            with self.assertRaises(ValueError):
                M["add_hours"]({}, rows, "kucoin", {("X", 1)}, {"t":1})


class Archive(unittest.TestCase):
    def test_all_paths(self):
        cases = M["analyze"]()
        self.assertEqual(len(cases), 16)
        for same in (True, False):
            group = [p for (_, a, b, _),p in cases.items() if (a == b) == same]
            self.assertEqual(sum(len(p["reviews"]) for p in group), 9744)
            self.assertEqual(sum(len(p["sales"]) for p in group), 420)
            for path in group:
                cash = F(8)
                prior = ""
                for r in path["sales"]:
                    self.assertLess(prior, r["decision"])
                    self.assertEqual(F(r["cap"]), min(F(".62"), cash/10))
                    cash += F(r["credit"])-F(r["debit"])
                    self.assertEqual(F(r["settled"]), cash)
                    prior = r["exit"]
                self.assertEqual(cash, F(path["cash"]))


if __name__ == "__main__":
    unittest.main()
