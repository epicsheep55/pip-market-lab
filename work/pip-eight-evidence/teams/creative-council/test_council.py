"""Synthetic tests only. No tape or result access."""
import itertools
import math
import unittest

from council import CH, D, H, S, T, Vote, ballots, clock, compact, compare, decide


def flat():
    return {k: (100., 101., 99., 100., 500.) for k in range(-8*D, 5*D, S)}


def votes(marks):
    return tuple(Vote(None, None, mark) for mark in marks)


class CouncilTests(unittest.TestCase):
    def test_all_binary_states(self):
        for marks in itertools.product("YN", repeat=15):
            calls = votes(marks)
            a, risk, base = decide(calls, 12)
            b, _, extended = decide(calls, 15)
            self.assertEqual(risk, "N" in marks[:2])
            self.assertEqual(base, marks[:12].count("N") <= 2 and not risk)
            self.assertEqual(extended, marks.count("N") <= 2 and not risk)
            self.assertFalse(extended and not base)
            self.assertEqual(b-a, marks[12:].count("Y"))

    def test_missing_votes_never_lower_threshold(self):
        qs = votes("Y"*10 + "AA" + "YYY")
        self.assertEqual(decide(qs, 12), (10, False, True))
        self.assertEqual(decide(qs, 15), (13, False, True))
        self.assertEqual(decide(votes("Y"*10+"AA"+"YYA"), 15), (12, False, False))
        for mark in ("N", "A"):
            for i in (0, 1):
                marks = list("Y"*15)
                marks[i] = mark
                for n in (12, 15):
                    self.assertEqual(decide(votes(marks), n), (n-1, True, False))

    def test_flat_and_boundary_conditions(self):
        calls = ballots(flat(), 0)
        self.assertEqual([i for i, item in enumerate(calls, 1) if item.verdict == "Y"], [1, 2, 6, 7, 11])
        self.assertEqual(compare(1, 500, 500).verdict, "Y")
        self.assertEqual(compare(2, .12, .12).verdict, "N")
        self.assertEqual(compare(15, 0, 0).verdict, "N")
        self.assertEqual(compare(15, 4, 4).verdict, "Y")
        self.assertEqual(compare(15, math.nan, 4).verdict, "A")

    def test_constructed_recovery(self):
        q = flat()
        q[-3*H] = (100., 101., 93., 98., 500.)
        q[-H-S] = (98., 99., 95., 96., 500.)
        q[-2*D] = (100., 109., 99., 100., 500.)
        for k in range(-H, 0, S):
            q[k] = (99., 101., 98., 100., 600.)
        calls = ballots(q, 0)
        self.assertEqual(calls[4], Vote(93., 99., "Y"))
        self.assertEqual(calls[5], Vote(100., 99., "Y"))
        self.assertEqual(calls[7], Vote(100., 96., "Y"))
        self.assertEqual(calls[8], Vote(12, 7, "Y"))
        self.assertEqual(calls[9], Vote(98., 95., "Y"))
        self.assertEqual(calls[10], Vote(37200., 36000., "Y"))
        self.assertEqual(calls[11], Vote(109., 105., "Y"))
        self.assertEqual(calls[13], Vote(7200., 0., "Y"))
        self.assertEqual(calls[14], Vote(9., 14., "N"))

    def test_no_lookahead(self):
        q = flat()
        hist = {k: v for k, v in q.items() if k < 0}
        q[0] = (500., 999., 10., 888., 1000000.)
        self.assertEqual(ballots(hist, 0), ballots(q, 0))
        self.assertEqual(ballots(q, 0), ballots(flat(), 0))

    def test_abstain_on_missing_input_and_abort_replay(self):
        for bad in (None, (100., 101., 99., 100., math.nan)):
            q = flat()
            if bad is None:
                del q[-S]
            else:
                q[-S] = bad
            calls = ballots(q, 0)
            self.assertEqual(calls[0].verdict, "A")
            self.assertEqual(calls[10].verdict, "A")
            self.assertEqual(calls[12].verdict, "A")
            self.assertTrue(decide(calls, 12)[1])
            with self.assertRaises(ValueError):
                clock(q, 0, 5*D)
        empty = flat()
        for k in range(-CH, 0, S):
            empty[k] = (100., 101., 99., 100., 0.)
        self.assertEqual(ballots(empty, 0)[12].verdict, "A")

    def test_embargo(self):
        times = list(clock(flat(), 0, 5*D))
        self.assertEqual(times, list(range(0, 2*D, CH)))
        self.assertLessEqual(times[-1]+T+S, 5*D)
        self.assertGreater(times[-1]+CH+T+S, 5*D)

    def test_dollar_fields(self):
        result = compact(dict(n=3, win=1, net=-.001, no_best=-.013), dict(net=-.021))
        self.assertEqual(result, dict(n=3, wins=1, net=-.001, stress=-.021, no_best=-.013))


if __name__ == "__main__":
    unittest.main()
