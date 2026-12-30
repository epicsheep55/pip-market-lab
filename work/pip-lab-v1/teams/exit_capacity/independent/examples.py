"""Synthetic failure tests. No use of the historical observations."""
from dataclasses import replace
import unittest

from archive import N, Candle, Rule, START, H, HEADER, SYMS, parse, validate
from calculate import (MONTHS, PAR, ZERO, Holding, Replay, Signals, budget, passive,
                       piece, proposed, tick, winner)
from measures import drawdown, groups, window

LOT = Rule(*map(N, ("1", "0.01", "2", "5000", "10", "1000000")))
WIDE = Rule(*map(N, ("0.001", "0.01", "0.001", "50000", "0.1", "1000000")))
BAR = Candle(*map(N, ("100", "101", "99", "100", "50000", "5000000")))


def fixture(name="SOL", base=START, first=-1, last=40):
    data = {name: {base + n*H: BAR for n in range(first, last)}}
    return data, {name: WIDE}


def synthetic(data, rules, stop=10, slots=1, d=START, method="patient", signal=None):
    return Replay(data, rules, signal or (lambda t: "SOL"), slots, 10, method).replay(
        end=d + stop*H, start=d)


class Tests(unittest.TestCase):
    def test_source_shape_and_clock(self):
        row = "3600,100,110,90,100,7,701"
        for bad in ("1800,1,1,1,1,1,1", row+",3", row+"\n"+row,
                    "7200,1,1,1,1,1,1\n"+row, "x,1,1,1,1,1,1"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    parse((HEADER+"\n"+bad).encode(), 0, H*3)
        with self.assertRaises(ValueError):
            parse(b"invalid", 0, H)

    def test_gap_and_invalid(self):
        rows = ["0,1,2,1,1,1,1", "3600,1,1,1,1,0,1", "10800,1,1,1,2,1,1",
                "14400,NaN,1,1,1,1,1", "18000,1,1,1,1,1,-1"]
        result, counts = parse(("\n".join([HEADER]+rows)).encode(), 0, 6*H)
        self.assertEqual(list(result), [0])
        self.assertEqual(counts["invalid"], [H, 3*H, 4*H, 5*H])
        self.assertEqual(counts["absent"], [2*H])
        with self.assertRaises(ValueError):
            validate({name: counts for name in SYMS})

    def test_rounding_limits(self):
        self.assertEqual(tick(WIDE, N("100.001"), 10, True), N("100.11"))
        self.assertEqual(tick(WIDE, N("100.001"), 10), N("99.90"))
        self.assertEqual(budget(N("40000.10")), N("3100"))
        q, p = proposed(WIDE, N(100), N(3100), N(500000), 10)
        self.assertLessEqual(q*p*N("1.001"), 3100)
        self.assertGreater((q+WIDE.lot)*p*N("1.001"), 3100)
        self.assertEqual(proposed(WIDE, N(100), N(3100), q*p*100, 10), (q,p))
        self.assertEqual(proposed(WIDE, N(100), N(3100), q*p*100-N(".01"), 10), "turnover")
        self.assertEqual(proposed(LOT, N(5), N(11), N(10000), 10), "stop_size")

    def test_exhaustive_sale(self):
        # Brute-force all legal subsets of small integer holdings as an oracle.
        for price in map(N, ["0.75", "1", "4.50", "13"]):
            for initial in map(N, range(1, 30)):
                for cap in map(N, range(0, 75, 3)):
                    legal = [q for q in map(N, range(1, int(initial)+1))
                             if LOT.legal(q, price) and price*q <= cap
                             and (q == initial or LOT.legal(initial-q, price))]
                    self.assertEqual(piece(LOT, price, initial, cap), max(legal, default=ZERO))

    def test_stranded_and_dust(self):
        self.assertEqual(piece(LOT, N(4), N(10), N(34)), 7)
        self.assertEqual(piece(LOT, N(4), N(5), N(16)), 0)
        self.assertEqual(piece(LOT, N(2), N(3), None), 0)
        self.assertEqual(piece(LOT, ZERO, N(10), None), 0)
        self.assertEqual(piece(LOT, N(5), N(3), None), 3)

    def test_selection_is_causal(self):
        data = {s: fixture(s, first=-168, last=1)[0][s] for s in SYMS}
        for s in SYMS:
            data[s][START-H] = replace(BAR, close=N(101))
        self.assertEqual(Signals(data)(START), "BNB")
        data["BTC"][START] = replace(BAR, close=N(5000))
        self.assertEqual(Signals(data)(START), "BNB")
        del data["ZEC"][START-168*H]
        with self.assertRaises(KeyError):
            Signals(data)(START)
        self.assertIsNone(winner({s:[1.0]*168 for s in SYMS}))
        self.assertEqual(winner({s:[1.0]*167 + [0.5 if s=="ETH" else 1.0] for s in SYMS}),
                         "ETH")

    def test_reject_at_entry(self):
        data, rules = fixture()
        data["SOL"][START] = replace(BAR, turnover=N(3))
        run = synthetic(data, rules, stop=3)
        self.assertEqual(run.reviews, {"E_turnover": 1})
        self.assertEqual(run.cash, PAR)
        data["SOL"][START-H] = replace(BAR, turnover=N(3))
        run = synthetic(data, rules, stop=3)
        self.assertEqual(run.reviews, {"D_turnover": 1})

    def test_queued_over_midnight_and_fees(self):
        d = MONTHS[0] - 6*H
        data, rules = fixture(base=d)
        for n in range(1, 7):
            data["SOL"][d+n*H] = replace(BAR, low=N(70 if n==1 else 99),
                                          turnover=N(100 if n==1 else 20000))
        run = synthetic(data, rules, d=d)
        sales = [e for e in run.events if e.kind=="sell"]
        self.assertEqual(sales[0].t, d+2*H)
        self.assertEqual(sales[0].qty, N("0.010"))
        self.assertTrue(all(e.reason=="stop" for e in sales))
        self.assertEqual(sales[-1].left, 0)
        self.assertEqual(run.history[d+6*H].partial, ("SOL",))
        self.assertEqual(run.history[d+6*H].queued, ("SOL",))
        self.assertEqual(run.reviews["full"], 1)
        self.assertEqual(run.cash, PAR - run.events[0].value + sum(e.value for e in sales))
        month = window(run, d, d+6*H)
        self.assertEqual(month["closed"], 0)
        self.assertEqual(month["net"], sum(e.qty for e in sales[:4]) *
                         (N("99.90")*N(".999") - N("100.1")*N("1.001")))
        self.assertEqual(window(run, d+6*H, d+10*H)["closed"], 1)
        self.assertEqual(len(list(groups(run, d+10*H))), 3)

    def test_gap_price_and_immediate_control(self):
        data, rules = fixture()
        data["SOL"][START+H] = replace(BAR, low=N(70), turnover=N(2))
        data["SOL"][START+2*H] = replace(BAR, open=N(50), low=N(49))
        immediate = synthetic(data, rules, stop=5, method="immediate")
        delayed = synthetic(data, rules, stop=5)
        self.assertEqual(immediate.events[1].px, N("49.95"))
        self.assertEqual(immediate.events[1].left, 0)
        self.assertEqual(delayed.events[1].qty, 0)
        self.assertEqual(delayed.events[2].px, N("99.90"))
        self.assertEqual(delayed.events[2].reason, "stop")

    def test_last_low_priority(self):
        for low, why in ((N(80), "stop"), (N(99), "time")):
            data, rules = fixture()
            data["SOL"][START+24*H] = replace(BAR, low=low)
            data["SOL"][START+25*H] = replace(BAR, low=N(5))
            run = synthetic(data, rules, stop=26)
            self.assertEqual((run.events[1].t, run.events[1].reason), (START+25*H, why))

    def test_no_reentry_on_sale_hour(self):
        data, rules = fixture()
        data["SOL"][START+5*H] = replace(BAR, low=N(80))
        run = synthetic(data, rules, stop=9, slots=3)
        self.assertEqual(run.reviews["held"], 1)
        self.assertEqual(run.events[1].t, START+6*H)
        self.assertEqual(run.cash, PAR + run.gain)

    def test_reduced_cap_on_next_open(self):
        data, rules = fixture()
        data.update(fixture("BTC")[0])
        rules["BTC"] = WIDE
        data["SOL"][START+5*H] = replace(BAR, low=N(70))
        data["SOL"][START+6*H] = replace(BAR, open=N(50), low=N(50))
        run = synthetic(data, rules, stop=8, slots=3, signal=lambda d: "SOL" if d==START else "BTC")
        self.assertEqual(run.events[-1].symbol, "BTC")
        self.assertLess(run.events[-1].value, N(3050))
        self.assertLessEqual(run.events[-1].value, budget(run.history[START+7*H].settled))

    def test_passive_clock(self):
        data, rules = fixture()
        data["SOL"][START+6*H] = replace(BAR, open=N(300), high=N(305))
        e = passive(data, rules, 1, 10, "patient", START+30*H)
        self.assertEqual(e.reason, "ok")
        self.assertGreater(e.value, N(6000))
        data["SOL"][START] = replace(BAR, turnover=N(9))
        self.assertEqual(passive(data, rules, 1, 10, "patient", START+30*H).reason, "blocked")

    def test_drawdown(self):
        a = drawdown(map(N, (100, 50, 300, 200)))
        self.assertEqual(a["max_dollars"], 100)
        self.assertEqual(a["max_fraction"], N(".5"))
        self.assertIsNone(drawdown([N(100), None, N(500)]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
