"""Synthetic movement checks. Run directly with Python 3.12 -B -I -S."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
reconcile = run_path(str(HERE / "movement.py"))["reconcile"]
common = run_path(str(HERE.parents[1] / "round25/common.py"))
EVENT_FIELDS = run_path(str(HERE.parent / "contract.py"))["EVENT_FIELDS"]

# Round 26 Costs handoff, with every deposit receipt removed from the sale.
ROW = dict(common["example_row"](), before=8_000_000, after_entry=7_380_000, after=7_874_499)
OPEN = dict(ROW, status="open", exit=None, exit_ref=None, review_ref=None,
            after=ROW["after_entry"], reason="missing sale")
DEPOSIT = 117_999
LATER = "2026-02-01T00:00:00Z"


def refund(amount=DEPOSIT, at=ROW["exit"], seq=2):
    fields = dict(id=f"refund-{seq}", trade_id=ROW["id"], rule=ROW["rule"],
                  at=at, amount=amount, sequence=seq)
    source = common["digest"](["synthetic", seq])
    review = common["digest"](dict(source=source, event=fields, sale=ROW["review_ref"]))
    return dict(fields, source_ref=source, review_ref=review)


class MovementTests(unittest.TestCase):
    def test_no_return(self):
        self.assertEqual(reconcile(ROW, DEPOSIT, []), dict(cash=7_874_499, reserved=117_999,
            outstanding=0, returned=0, events=[
                dict(at=ROW["entry"], sequence=0, kind="buy", amount=620_000, cash=7_380_000, reserved=117_999),
                dict(at=ROW["exit"], sequence=1, kind="sell", amount=494_499, cash=7_874_499, reserved=117_999)]))

    def test_open_is_full_debit_including_deposit(self):
        result = reconcile(OPEN, DEPOSIT, [])
        self.assertEqual((result["cash"], result["outstanding"], result["reserved"], result["returned"]),
                         (7_380_000, 620_000, 117_999, 0))
        self.assertEqual([e["kind"] for e in result["events"]], ["buy"])

    def test_same_second_release_follows_sale(self):
        result = reconcile(ROW, DEPOSIT, [refund()])
        self.assertEqual((result["cash"], result["reserved"], result["returned"]), (7_992_498, 0, 117_999))
        self.assertEqual(result["events"][:2], reconcile(ROW, DEPOSIT, [])["events"])
        self.assertEqual(result["events"][2], dict(at=ROW["exit"], sequence=2, kind="refund",
                         amount=117_999, cash=7_992_498, reserved=0))

    def test_partial_and_unpaid(self):
        result = reconcile(ROW, DEPOSIT, [refund(20_000), refund(80_000, LATER, 3)])
        self.assertEqual((result["cash"], result["reserved"], result["returned"]), (7_974_499, 17_999, 100_000))
        self.assertEqual(result["events"][-1]["at"], LATER)
        self.assertEqual(result["events"][-2]["cash"], 7_894_499)

    def test_conservation_and_source_order(self):
        payments = [refund(1), refund(2, seq=3), refund(DEPOSIT - 3, LATER, 4)]
        prior = deepcopy((ROW, payments))
        result = reconcile(ROW, DEPOSIT, payments)
        self.assertEqual((ROW, payments), prior)
        cash = ROW["before"]
        for i, event in enumerate(result["events"]):
            self.assertEqual(set(event), EVENT_FIELDS)
            self.assertEqual(event["sequence"], i)
            cash += event["amount"] if i else -event["amount"]
            self.assertEqual(cash, event["cash"])
            if i >= 1:
                self.assertEqual(event["cash"] + event["reserved"], ROW["after"] + DEPOSIT)
        self.assertEqual(cash, 7_992_498)

    def test_zero_deposit(self):
        result = reconcile(ROW, 0, [])
        self.assertEqual((result["cash"], result["reserved"], result["returned"]), (ROW["after"], 0, 0))
        with self.assertRaises(ValueError):
            reconcile(ROW, 0, [refund(1)])

    def test_zero_proceeds(self):
        result = reconcile(dict(ROW, after=ROW["after_entry"]), DEPOSIT, [refund()])
        self.assertEqual(result["events"][1]["amount"], 0)
        self.assertEqual(result["cash"], 7_497_999)

    def test_overpayment_in_total(self):
        for returns in ([refund(DEPOSIT + 1)], [refund(), refund(1, seq=3)],
                        [refund(DEPOSIT - 1), refund(2, LATER, 3)]):
            with self.subTest(returns=returns), self.assertRaises(ValueError):
                reconcile(ROW, DEPOSIT, returns)

    def test_invalid_refund_amount(self):
        for value in (0, -1, True, False, None, 1.0, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile(ROW, DEPOSIT, [refund(value)])

    def test_missing_sale_blocks_release(self):
        with self.assertRaises(ValueError):
            reconcile(OPEN, DEPOSIT, [refund()])
        for field in ("exit", "after"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                reconcile(dict(OPEN, **{field: ROW[field]}), DEPOSIT, [])

    def test_wrong_chronology(self):
        for payments in ([refund(1, ROW["entry"])], [refund(1, LATER), refund(1, seq=3)],
                         [refund(1, seq=3)], [refund(1, seq=2.0)], [refund(1), refund(1, seq=2)]):
            with self.subTest(payments=payments), self.assertRaises(ValueError):
                reconcile(ROW, DEPOSIT, payments)

    def test_unknown_or_invalid_times(self):
        for value in (None, 7, "2026-02-30T00:00:00Z", "2026-02-01T00:00:00+00:00"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile(ROW, DEPOSIT, [refund(at=value)])

    def test_invalid_deposit(self):
        for value in (None, True, -1, 0.0, "1", 620_001):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile(ROW, value, [])
        self.assertEqual(reconcile(ROW, 620_000, [])["reserved"], 620_000)

    def test_invalid_rows(self):
        for change in (dict(before=True), dict(before=7_380_000), dict(after_entry=None),
                       dict(after_entry=-1), dict(after=7_379_999), dict(after=0.0),
                       dict(exit=ROW["signal"]), dict(status="missed")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reconcile(dict(ROW, **change), DEPOSIT, [])

    def test_bad_inputs(self):
        for row, payments in ((None, []), ({}, []), (ROW, None), (ROW, [None]), (ROW, [{}])):
            with self.subTest(row=row, payments=payments), self.assertRaises(ValueError):
                reconcile(row, DEPOSIT, payments)


if __name__ == "__main__":
    unittest.main()
