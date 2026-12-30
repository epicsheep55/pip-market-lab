"""Independent comparison checks on the pinned tables and isolated negative cases."""
from decimal import Decimal
import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
audit = runpy.run_path(str(HERE / "audit.py"))
proof = audit["proof"]


class Restart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = runpy.run_path(str(HERE.parent / "inputs.py"))["load"]()
        cls.out = proof(*cls.data)
        cls.pairs = cls.out["pairs"]

    def edited(self, table, index, **changes):
        inputs = list(self.data)
        rows = inputs[table] = list(inputs[table])
        rows[index] = dict(rows[index], **changes)
        return inputs

    def test_intersections(self):
        self.assertEqual(json.loads(json.dumps(self.out)), self.out)
        self.assertEqual(set(self.pairs), {"kucoin|0", "kucoin|200", "binance|0", "binance|200"})
        for k, p in self.pairs.items():
            n = 14 if k.startswith("kucoin") else 16
            for metric in ("slot", "review", "decision", "choice", "interval", "path", "purchased_lot",
                           "closed_lot", "priced_lot", "price", "flow", "net"):
                self.assertEqual(p[metric], {"shared": 488 if metric in ("slot", "review") else n,
                                             "full_only": 0, "restart_only": 0, "first": None})
            for counts in p["exit_labels"].values():
                self.assertEqual(sum(counts.values()), n)
            self.assertEqual(p["settled"]["shared"], 0)
            self.assertEqual(p["settled"]["first"]["decision"], "2026-08-02T18:00Z")

    def test_source_indices_and_first_sale(self):
        sales, reviews = self.data[:2]
        for p in self.pairs.values():
            for w in ("full", "restart"):
                slot, sale = p["first_review"][w], p["first_sale"][w]
                self.assertEqual((slot["decision"], slot["status"], slot["sale_index"]),
                                 ("2026-08-01T00:00Z", "blank", None))
                self.assertEqual((sale["decision"], sale["symbol"], sale["exit"]),
                                 ("2026-08-02T18:00Z", "SOL", "2026-08-05T19:00Z"))
                self.assertEqual(reviews[sale["review_index"]]["decision"], sale["decision"])
                self.assertEqual(sales[sale["sale_index"]]["decision"], sale["decision"])
                self.assertEqual(sales[sale["sale_index"]]["window"], w)

    def test_july_decisions_are_excluded(self):
        for key, p in self.pairs.items():
            f = p["opening"]["full"]
            self.assertEqual(p["opening"]["restart"], {"cash_before_first_slot": "8", "position": None})
            old = f["position"]
            self.assertLess(old["decision"], self.out["start"])
            self.assertEqual((old["symbol"], old["exit"]),
                             ("BNB", "2026-08-01T07:00Z") if key.startswith("kucoin")
                             else ("ZEC", "2026-08-02T13:00Z"))
            self.assertEqual(Decimal(f["cash_before_first_slot"]) + Decimal(old["credit"]),
                             Decimal(old["settled"]))
            self.assertEqual(old["sale_index"] + 1, p["first_sale"]["full"]["sale_index"])

    def test_decimal_equivalence(self):
        index = self.pairs["kucoin|0"]["first_sale"]["restart"]["sale_index"]
        args = self.edited(0, index, units=self.data[0][index]["units"] + "000")
        self.assertEqual(proof(*args), self.out)

    def test_rejected_as_sale(self):
        with self.assertRaises(ValueError):
            proof(*self.edited(1, 7799, status="close"))
        with self.assertRaises(ValueError):
            proof(*self.edited(1, 7792, status="bought", symbol="X"))

    def test_missing_or_duplicate_calendar_row(self):
        with self.assertRaises(ValueError):
            proof(*self.edited(1, 7792, decision=self.data[1][7793]["decision"]))
        with self.assertRaises(ValueError):
            proof(self.data[0], self.data[1][:-1], *self.data[2:])

    def test_invalid_clock_and_identity(self):
        for changes in ({"exit": "2026-08-05T18:00Z"}, {"reason": "stop"}, {"symbol": "X"},
                        {"entry": "2026-08-02T18:00Z"}, {"feed": "wrong"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                proof(*self.edited(0, 360, **changes))

    def test_missing_cash_or_improper_reset(self):
        for i, changes in ((76, {"settled": "0"}), (360, {"settled": self.data[0][77]["settled"]}),
                           (360, {"units": "NaN"}), (360, {"net": "0"})):
            with self.subTest(i=i, changes=changes), self.assertRaises(ValueError):
                proof(*self.edited(0, i, **changes))

    def test_account_and_agreement(self):
        for changes in ({"sales": "1"}, {"remaining_cash": "0"}, {"unresolved": "1"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                proof(*self.edited(2, 0, **changes))
        with self.assertRaises(ValueError):
            proof(*self.data[:3], dict(self.data[3], hold_hours=71))

    def test_review_difference_preserves_refusal(self):
        args = self.edited(1, 7792, status="close", symbol="X")
        pair = proof(*args)["pairs"]["kucoin|0"]
        self.assertEqual(pair["review"]["shared"], 487)
        self.assertEqual(pair["review"]["first"]["restart"]["review_index"], 7792)
        self.assertIsNone(pair["review"]["first"]["restart"]["sale_index"])
        self.assertIsNone(pair["choice"]["first"])


class Divergence(unittest.TestCase):
    def test_synthetic_independent_levels(self):
        base = dict(decision="T", entry="U", exit="V", reason="time", symbol="X",
                    units=Decimal("2"), buy=Decimal(".1"), sell=Decimal(".2"),
                    debit=Decimal(".20"), credit=Decimal(".40"), net=Decimal(".20"),
                    review_index=40, sale_index=4)
        for key, stable, changed in (("symbol", "interval", "choice"),
                                     ("exit", "choice", "path"),
                                     ("units", "path", "closed_lot"),
                                     ("buy", "closed_lot", "priced_lot"),
                                     ("net", "priced_lot", "flow")):
            other = dict(base, review_index=91, sale_index=8)
            other[key] = "Y" if isinstance(base[key], str) else Decimal("3")
            def compare(k):
                return audit["_compare"]({"T": base}, {"T": other}, audit["KEYS"][k])
            with self.subTest(field=key):
                self.assertIsNone(compare(stable)["first"])
                diff = compare(changed)
                self.assertEqual((diff["full_only"], diff["restart_only"]), (1, 1))
                self.assertEqual(diff["first"]["full"]["review_index"], 40)
                self.assertEqual(diff["first"]["restart"]["sale_index"], 8)

    def test_first_one_sided_sale(self):
        row = dict(decision="A", symbol="X", review_index=12, sale_index=2)
        common = dict(row, decision="B", review_index=15, sale_index=3)
        diff = audit["_compare"]({"A": row, "B": common}, {"B": common}, audit["CHOICE"])
        self.assertEqual((diff["shared"], diff["full_only"], diff["restart_only"]), (1, 1, 0))
        self.assertIsNone(diff["first"]["restart"])
        self.assertEqual(diff["first"]["decision"], "A")


if __name__ == "__main__":
    unittest.main()
