"""Hand-calculated synthetic balances. Run with Python 3.12 -B -I -S."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

verify = run_path(str(Path(__file__).with_name("independent.py")))["verify"]
BUY = "2028-01-31T00:00:00Z"
SELL = "2028-02-01T00:00:00Z"
END = "2028-03-01T00:00:00Z"


def fixture():
    # Minimal input slice for arithmetic. No genuine evidence or verification.
    row = dict(id="sample", rule="r", status="closed", entry=BUY, exit=SELL,
               before=8_000_000, after_entry=7_380_000, after=7_875_000, costs_ref="c")
    cost = dict(items=dict(refundable_setup=dict(amount=118_000)))
    case = dict(rule=dict(start="2028-01-01T00:00:00Z"), rows=[row], as_of=END,
                receipts={"c":cost})
    claim = dict(trade_id="sample", refundable_setup=118_000, due_at=SELL)
    refunds = [dict(at=t, amount=amount, id=f"refund-{seq}", sequence=seq,
                    trade_id="sample",rule="r") for seq, t, amount in (
                        (2, SELL, 20_000), (3, SELL, 30_000), (4, END, 68_000))]
    envelope = dict(case=case,claims=[claim],refunds=refunds)
    events = [dict(sequence=i, at=t, kind=k, amount=a, cash=c, reserved=r)
              for i,t,k,a,c,r in (
                  (0, BUY, "buy", 620_000, 7_380_000, 118_000),
                  (1, SELL, "sell", 495_000, 7_875_000, 118_000),
                  (2, SELL, "refund", 20_000, 7_895_000, 98_000),
                  (3, SELL, "refund", 30_000, 7_925_000, 68_000),
                  (4, END, "refund", 68_000, 7_993_000, 0))]
    months = [dict(month="2028-01", full=True, opening_cash=8_000_000, purchases=620_000,
                   sale_proceeds=0, refunds=0, closing_cash=7_380_000, closing_refundable=118_000),
              dict(month="2028-02", full=True, opening_cash=7_380_000, purchases=0,
                   sale_proceeds=495_000, refunds=50_000, closing_cash=7_925_000, closing_refundable=68_000),
              dict(month="2028-03", full=False, opening_cash=7_925_000, purchases=0,
                   sale_proceeds=0, refunds=68_000, closing_cash=7_993_000, closing_refundable=0)]
    report = dict(held=False, completed=1,open=0,outstanding=0, returned=118_000,
                  refunds=3, cash=7_993_000,reserved=0, synthetic=True, live_authority=False,
                  verified_trades=0, events=events, months=months)
    return envelope, report


class BalanceAudit(unittest.TestCase):
    def test_sale_and_partial_credits_then_midnight_cutoff(self):
        env, result = fixture()
        saved = deepcopy((env,result))
        self.assertIsNone(verify(env,result))
        self.assertEqual(saved, (env,result))

    def test_just_before_sale_no_proceeds_or_refund(self):
        env, result = fixture()
        case = env["case"]
        case["rows"][0].update(status="open", exit=None, after=7_380_000)
        case["as_of"] = "2028-01-31T23:59:59Z"
        env["claims"][0]["due_at"] = None
        env["refunds"].clear()
        result.update(held=True, completed=0, open=1, outstanding=620_000, returned=0,
                      refunds=0, cash=7_380_000, reserved=118_000,
                      events=result["events"][:1], months=result["months"][:1])
        self.assertIsNone(verify(env,result))
        result["cash"] += 495_000
        with self.assertRaises(ValueError):
            verify(env,result)

    def test_due_and_overdue_do_not_release_funds(self):
        for cutoff in (SELL, "2028-02-02T00:00:00Z"):
            env, result = fixture()
            env["case"]["as_of"] = cutoff
            env["refunds"].clear()
            result.update(held=True, reserved=118_000, cash=7_875_000, returned=0, refunds=0,
                          events=result["events"][:2],months=result["months"][:2])
            result["months"][1].update(full=False,refunds=0,closing_cash=7_875_000,
                                        closing_refundable=118_000)
            self.assertIsNone(verify(env,result))

    def test_no_future_cash_at_sale_between_partial_credits_or_at_cutoff(self):
        for i in range(5):
            with self.subTest(event=i):
                env, result = fixture()
                event = result["events"][i]
                event["cash"] += 1
                event["reserved"] -= 1
                with self.assertRaises(ValueError):
                    verify(env,result)

    def test_partial_credit_stays_reserved_at_leap_month_end(self):
        env, result = fixture()
        env["case"]["as_of"] = "2028-02-29T23:59:59Z"
        env["refunds"].pop()
        result["events"].pop()
        result["months"].pop()
        result.update(held=True, cash=7_925_000, reserved=68_000, refunds=2, returned=50_000)
        self.assertIsNone(verify(env,result))

    def test_each_month_field_checked_independently(self):
        for field in fixture()[1]["months"][0]:
            with self.subTest(field=field):
                env, result = fixture()
                month = result["months"][1]
                del month[field]
                with self.assertRaises(ValueError):
                    verify(env,result)

    def test_every_report_total_and_flag_checked(self):
        for key in fixture()[1].keys() - {"events","months"}:
            with self.subTest(key=key):
                env, result = fixture()
                result[key] = float(result[key])  # equality alone must not accept floats
                with self.assertRaises(ValueError):
                    verify(env,result)

    def test_sequence_matters_even_for_same_second(self):
        env, result = fixture()
        result["events"][2:4] = reversed(result["events"][2:4])
        with self.assertRaises(ValueError):
            verify(env,result)

    def test_bad_refund_source_or_amount_rejected(self):
        for edit in (dict(at=BUY),dict(at="2028-03-01T00:00:01Z"),dict(amount=68_001),
                     dict(sequence=3),dict(id="refund-3"),dict(amount=True),dict(trade_id="unrelated")):
            with self.subTest(edit=edit):
                env, result = fixture()
                env["refunds"][-1].update(edit)
                with self.assertRaises(ValueError):
                    verify(env,result)

    def test_no_deposit_no_claim(self):
        env, result = fixture()
        env["claims"].clear()
        env["case"]["receipts"]["c"]["items"]["refundable_setup"]["amount"] = 0
        env["refunds"].clear()
        result.update(cash=7_875_000, returned=0, refunds=0, events=result["events"][:2])
        for event in result["events"]:
            event["reserved"] = 0
        for month in result["months"]:
            month.update(refunds=0, closing_refundable=0)
        result["months"][1].update(closing_cash=7_875_000)
        result["months"][2].update(opening_cash=7_875_000, closing_cash=7_875_000)
        self.assertIsNone(verify(env,result))


if __name__ == "__main__":
    unittest.main()
