import json
from pathlib import Path
import runpy
import unittest


HERE = Path(__file__).resolve().parent
audit = runpy.run_path(str(HERE / "audit.py"))
proof = audit["proof"]


class ReviewTape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = runpy.run_path(str(HERE.parent / "inputs.py"))["load"]()
        cls.result = proof(*cls.data)

    def altered(self, table, index, **changes):
        inputs = list(self.data)
        inputs[table] = list(inputs[table])
        inputs[table][index] = dict(inputs[table][index], **changes)
        with self.assertRaises(ValueError):
            proof(*inputs)

    def test_all_calendars_and_statuses(self):
        result = self.result
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["reviews"], 9744)
        self.assertEqual(result["matched_sales"], 420)
        self.assertEqual(result["counts"], dict(blank=6600, busy=1808, late=28,
                                               close=884, open=4, bought=420))
        self.assertEqual([x["reviews"] for x in result["accounts"]], [1948]*4 + [488]*4)
        self.assertEqual([x["counts"]["bought"] for x in result["accounts"]],
                         [91, 91, 89, 89, 14, 14, 16, 16])

    def test_boundary_coverage(self):
        self.assertEqual(self.result["blank_while_occupied"], 3112)
        self.assertEqual(self.result["blank_in_late_zone"], 64)
        self.assertEqual(self.result["busy_in_late_zone"], 4)
        self.assertEqual(self.result["reviews_at_exit_hour"], 0)

    def test_synthetic_exit_hour_and_planned_sale_deadline(self):
        forced, hour, end = audit["_forced"], audit["HOUR"], audit["END"]
        decision = end - 73 * hour
        self.assertEqual(forced("", decision, decision), "blank")
        self.assertEqual(forced("X", decision, decision), "busy")
        self.assertEqual(forced("X", decision, decision - hour), "late")
        self.assertIsNone(forced("X", decision - hour, None))

    def test_duplicate_gap_and_out_of_order(self):
        sales, reviews, accounts, agreement = self.data
        for tape in (reviews[1:], reviews + reviews[:1], [reviews[0]] + reviews,
                     [reviews[1], reviews[0]] + reviews[2:]):
            with self.assertRaises(ValueError):
                proof(sales, tape, accounts, agreement)
        self.altered(1, 0, decision="2025-08-01T01:00Z")
        self.altered(1, 0, micro="200")

    def test_bought_bijection(self):
        sales, reviews, accounts, agreement = self.data
        for tape in (sales[:-1], sales + sales[:1], [sales[0]] + sales):
            with self.assertRaises(ValueError):
                proof(tape, reviews, accounts, agreement)
        self.altered(0, 0, symbol="OTHER")
        self.altered(0, 0, decision=sales[1]["decision"])
        self.altered(0, 0, window="restart")

    def test_entry_exit_and_reason(self):
        sale = self.data[0][0]
        self.altered(0, 0, entry=sale["decision"])
        self.altered(0, 0, exit=sale["entry"])
        self.altered(0, 0, reason="stop")
        self.altered(0, 0, reason="stop", exit=sale["decision"])
        self.altered(0, 0, exit=sale["exit"].replace(":00Z", ":01Z"))

    def test_forced_status_cannot_be_changed(self):
        for old, new in (("blank", "busy"), ("busy", "late"), ("late", "bought"),
                         ("close", "busy"), ("open", "bought"), ("bought", "close")):
            index = next(i for i, r in enumerate(self.data[1]) if r["status"] == old)
            with self.subTest(old=old):
                self.altered(1, index, status=new)

    def test_duplicate_account_and_unsettled(self):
        for key in ("sales", "stops", "refused_close", "refused_open", "unresolved", "missing"):
            with self.subTest(key=key):
                self.altered(2, 0, **{key: "501"})
        self.altered(2, 0, micro="200")
        self.altered(2, 0, problem="outstanding")

    def test_changed_nomination_across_fee_cases(self):
        reviews = self.data[1]
        index = next(i for i, r in enumerate(reviews) if r["micro"] == "200"
                     and r["status"] == "busy")
        self.altered(1, index, symbol="OTHER")

    def test_usage_flags_and_counts(self):
        self.assertEqual(self.result["usage"], dict(first_bought=360, first_close=608,
                         first_open=4, repeated_bought=60, repeated_close=276))
        for old, new in (("", "computed"), ("shared_day", "computed"), ("computed", "shared_day")):
            index = next(i for i, r in enumerate(self.data[1]) if r["used"] == old)
            self.altered(1, index, used=new)
        sales, reviews, accounts, agreement = self.data
        usage = dict(agreement["usage"], first_bought=359)
        with self.assertRaises(ValueError):
            proof(sales, reviews, accounts, dict(agreement, usage=usage))


if __name__ == "__main__":
    unittest.main()
