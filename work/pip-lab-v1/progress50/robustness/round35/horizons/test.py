from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json
from pathlib import Path
import unittest


spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)
KEY = ("restart", "kucoin", "0")


def example(w, f, m):
    marks = {h: dict(exit=t, reason="time", sell="1", credit="0.49", net="-0.01", gross="0")
             for h, t in zip((1, 4, 12, 24), ("2026-08-01T02:00Z", "2026-08-01T05:00Z",
                                             "2026-08-01T13:00Z", "2026-08-02T01:00Z"))}
    return dict(window=w, signal=f, execution=f, micro=m, mode="daily", symbol="A",
                decision="2026-08-01T00:00Z", entry="2026-08-01T01:00Z", units="0.5",
                buy="1", debit="0.50", settled="8.05" if w == "full" else "7.99",
                marks=marks, **marks[24])


def cases():
    return {k: [example(*k)] for k in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}


class Repeats(unittest.TestCase):
    def test_counts_and_decimal_equivalence(self):
        data = cases()
        data[KEY][0]["units"] = "0.500"
        data[KEY][0]["marks"][1]["net"] = "-0.010"
        r = json.loads(json.dumps(audit.analyze(data)))
        self.assertEqual((r["rows"], r["distinct"], r["unique_lots"], r["repeated_lots"],
                          r["matched_marks"], r["fresh"]), (8, 1, 4, 4, 16, 0))

    def test_each_original_term(self):
        for field in ("buy", "debit", "sell", "credit", "net", "gross", "reason", "exit"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "original terms"):
                data = cases()
                data[KEY][0][field] = "2026-08-02T02:00Z" if field == "exit" else "2"
                audit.analyze(data)

    def test_each_mark(self):
        for h, field in product((1, 4, 12, 24), ("exit", "reason", "sell", "credit", "net", "gross")):
            with self.subTest(h=h, field=field), self.assertRaisesRegex(ValueError, "horizon marks"):
                data = cases()
                data[KEY][0]["marks"][h][field] = "1.000000000001"
                audit.analyze(data)

    def test_new_lot(self):
        data = cases()
        data[KEY][0]["units"] = "0.49"
        r = audit.analyze(data)
        self.assertEqual((r["unique_lots"], r["across_restarts"][0]["same_entry_units"]), (5, 0))

    def test_position_spans_boundary(self):
        data = cases()
        data["full", "kucoin", "0"][0].update(decision="2026-07-31T18:00Z",
                                               entry="2026-07-31T19:00Z", exit=audit.RESTART)
        r = audit.analyze(data)["across_restarts"][0]
        self.assertEqual((r["carried"], r["first"], r["second_only"]), (1, 0, 1))

    def test_missing_horizon(self):
        data = cases()
        del data[KEY][0]["marks"][12]
        with self.assertRaises(ValueError):
            audit.analyze(data)

    def test_repeated_decision_in_account(self):
        data = cases()
        data[KEY] *= 2
        with self.assertRaises(ValueError):
            audit.analyze(data)

    def test_reject_nonfinite(self):
        data = cases()
        data[KEY][0]["marks"][4]["credit"] = "NaN"
        with self.assertRaises(ValueError):
            audit.analyze(data)


if __name__ == "__main__":
    unittest.main()
