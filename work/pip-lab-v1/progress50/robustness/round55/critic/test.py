"""Run with Python 3.12 -B -I -S. Read-only, all checks in memory."""
import unittest
from datetime import datetime
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path

m = run_path(str(Path(__file__).with_name("module.py")))
H, END, MAXIMUM = m["H"], m["END"], m["MAXIMUM"]
stamp, wait, record, replay = (m[f] for f in ("stamp", "wait", "record", "replay"))
D = datetime.fromisoformat("2026-01-31T18:00Z")


def slot(d=D, lag=1, cap=MAXIMUM):
    return ("f", "0", d, "X", cap, lag)


def trade(d=D, lag=1, duration=12, debit="0.5", credit="0.4"):
    return (stamp(d), stamp(d+lag*H), stamp(d+duration*H), "X", debit, credit)


class Synthetic(unittest.TestCase):
    def test_restart_parity(self):
        times = [D-18*H, D, D+6*H, D+24*H, D+30*H]
        for name, expected in (("odd", [2, 2, 2, 2, 1]), ("even", [1, 1, 1, 1, 2]),
                               ("one", [1]*5), ("two", [2]*5)):
            self.assertEqual([wait(name, d) for d in times], expected)

    def test_exit_occupied_blank_wins(self):
        cal = [(D, "X"), (D+6*H, ""), (D+12*H, "X"), (D+18*H, "X")]
        book = {slot(): trade(), slot(D+18*H): "open"}
        r = replay(cal, "f", "0", "one", book)
        self.assertEqual([s for _, s in r["reviews"]], ["bought", "blank", "busy", "open"])
        self.assertEqual((r["sales"], r["cash"]), ([trade()], "7.900000000000"))

    def test_cutoff_priority(self):
        d = END-26*H
        r = replay([(d, "X"), (END-H, "")], "f", "0", "two", {slot(d, 2): "close"})
        self.assertEqual([s for _, s in r["reviews"]], ["late", "blank"])
        self.assertEqual(replay([(d, "X")], "f", "0", "one", {})["halt"], stamp(d))
        d = END-30*H
        r = replay([(d, "X"), (d+6*H, "X")], "f", "0", "two", {slot(d, 2): trade(d, 2)})
        self.assertEqual(r["reviews"][-1][1], "busy")

    def test_close_may_transfer(self):
        book = {}
        record(book, slot(), "close")
        r = replay([(D, "X")], "f", "0", "two", book)
        self.assertEqual(r["reviews"], [(stamp(D), "close")])
        with self.assertRaises(ValueError):
            record(book, slot(lag=2), "open")

    def test_unavailable_outcome_stops_before_assignment(self):
        for prior in ("open", trade()):
            book = {}
            record(book, slot(), prior)
            for feed, charge, asset, policy in (("f", "0", "X", "two"), ("z", "0", "X", "one"),
                                                ("f", "200", "X", "one"), ("f", "0", "Y", "one")):
                r = replay([(D, asset), (D+6*H, "")], feed, charge, policy, book)
                self.assertEqual(r, dict(halt=stamp(D), sales=[], reviews=[], cash=None))

    def test_changed_cap(self):
        cal = [(D+i*6*H, "X") for i in range(5)]
        book = {slot(d): trade(d, duration=2, debit="0.60", credit="0.10") for d, _ in cal}
        r = replay(cal, "f", "0", "one", book)
        self.assertEqual((r["halt"], len(r["sales"]), r["cash"]), (stamp(D+24*H), 4, None))
        record(book, slot(D+24*H, cap=F(3, 5)), "open")
        self.assertEqual(replay(cal, "f", "0", "one", book)["cash"], "6.000000000000")

    def test_reject_bad_terms_and_credits(self):
        row = dict(zip(m["FIELDS"], trade(duration=25, debit=".5005", credit=".5994")))
        row.update(reason="time", units="1", buy=".50", sell=".60", cap=".62",
                   settled="8.0989", net=".0989")
        args = (D, 1, "X", MAXIMUM, F(8), "0")
        self.assertEqual(m["check_trade"](row, *args)[:6], trade(duration=25, debit=".5005", credit=".5994"))
        for key, value in (("credit", ".5995"), ("debit", ".5004"), ("net", ".098"),
                           ("settled", "8.1"), ("units", "2"), ("cap", ".61"),
                           ("entry", stamp(D+2*H)), ("exit", stamp(D+26*H)), ("symbol", "Y")):
            with self.assertRaises(ValueError):
                m["check_trade"]({**row, key: value}, *args)


class Sealed(unittest.TestCase):
    def test_every_path(self):
        paths = m["analyze"]()
        self.assertEqual(len(paths), 32)
        self.assertEqual(sum(len(p["reviews"]) for p in paths.values()), 38976)
        self.assertEqual(sum(len(p["sales"]) for p in paths.values()), 2712)
        for (window, _, _, policy), p in paths.items():
            self.assertEqual(p["halt"], "")
            self.assertEqual(len(p["reviews"]), {"full": 1948, "restart": 488}[window])
            self.assertEqual([d for d, s in p["reviews"] if s == "bought"],
                             [s[0] for s in p["sales"]])
            prev = ""
            cash = F(8)
            for d, entry, exit_time, _, debit, credit in p["sales"]:
                self.assertGreater(d, prev)
                self.assertLessEqual(F(debit), min(MAXIMUM, cash/10))
                dt = datetime.fromisoformat(d)
                self.assertEqual(entry, stamp(dt + wait(policy, dt)*H))
                prev = exit_time
                cash += F(credit)-F(debit)
            self.assertEqual(cash, F(p["cash"]))


if __name__ == "__main__":
    unittest.main()
