"""Read-only identity checks and synthetic challenges. No restart rescoring."""
from decimal import Decimal
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import PANELS, _archive, _overlap, _pair, _panel, _reviews, analyze


def sale(**edits):
    r = dict(window="restart", decision="2026-08-01T00:00Z", symbol="ETH",
             entry="2026-08-01T01:00Z", exit="2026-08-02T01:00Z", reason="time",
             units="1", buy=".49", sell=".51", debit=".50", credit=".51",
             net=".01", gross=".02", settled="8.01", cap=".62")
    return dict(r, **edits)


class Identity(unittest.TestCase):
    def test_earlier_settlement_offset(self):
        before = sale(window="full", exit="2026-07-30T01:00Z", settled="8.30")
        current = sale(window="full", settled="8.31")
        d = _pair([before, current], [sale()])
        self.assertEqual((d["n"], d["exact"], d["settled_matches"], d["settled_offset"]),
                         (1, 1, 0, "0.30"))

    def test_wrong_offset(self):
        with self.assertRaises(ValueError):
            _pair([sale(window="full", settled="8.12")], [sale()])

    def test_duplicate_decision(self):
        with self.assertRaises(ValueError):
            _pair([sale(window="full")], [sale(), sale()])

    def test_changed_terms(self):
        with self.assertRaises(ValueError):
            _pair([sale(window="full", debit=".52")], [sale()])

    def test_missing_full_trade(self):
        with self.assertRaises(ValueError):
            _pair([], [sale()])

    def test_different_coin_same_decision(self):
        d = _overlap([sale()], [sale(symbol="BTC")])
        self.assertEqual((d["decisions"], d["buys"]), (1, 0))

    def test_different_quantity(self):
        d = _overlap([sale()], [sale(units="2")])
        self.assertEqual((d["endpoints"], d["lots"]), (1, 0))

    def test_same_lot_different_fees(self):
        d = _overlap([sale()], [sale(units="1.00", credit=".5098")])
        self.assertEqual((d["lots"], d["terms"]), (1, 0))

    def test_different_exit(self):
        d = _overlap([sale()], [sale(exit="2026-08-01T11:00Z", reason="stop")])
        self.assertEqual((d["buys"], d["endpoints"]), (1, 0))

    def test_missing_clock(self):
        with self.assertRaises(ValueError):
            _reviews([], [], [])

    def test_released_identity(self):
        sales = _archive()[2]["Sales.csv"]
        result = json.loads(json.dumps(analyze({k: _panel(sales, k, "full") for k in PANELS})))
        self.assertEqual(sum(s["exact"] for s in result.values()), 96)
        self.assertEqual(sum(s["settled_matches"] for s in result.values()), 0)
        for s in result.values():
            self.assertEqual(s["review_matches"], 488)
        restart = [r for r in sales if r["window"] == "restart"]
        for fields, count in ((("decision",), 33), (("decision", "symbol", "entry"), 34),
                              (("decision", "symbol", "entry", "exit", "units"), 57)):
            self.assertEqual(len({tuple(Decimal(r[k]) if k == "units" else r[k]
                                        for k in fields) for r in restart}), count)


if __name__ == "__main__":
    unittest.main()
