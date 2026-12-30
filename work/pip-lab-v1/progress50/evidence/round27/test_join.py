"""Lead checks of the combined reader. No real trade, approvals or market input."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from common import digest
from fixtures27 import example, attach, payment
import engine
from supplement import exercise, compare


class Combination(unittest.TestCase):
    def test_unchanged_case_and_status(self):
        env = example()
        previous = deepcopy(env)
        base_status = engine.status()
        old = engine.exercise(env["case"])
        report = exercise(env)
        self.assertEqual(env, previous)
        self.assertEqual(engine.exercise(env["case"]), old)
        self.assertEqual(old["record"]["cash"], report["events"][1]["cash"])
        self.assertEqual(old["record"]["cash"] + report["returned"], report["cash"])
        self.assertEqual(engine.status(), base_status)
        self.assertEqual(base_status, json.loads((Path(__file__).resolve().parent.parent /
                                                  "round25/Status.json").read_bytes()))
        self.assertEqual((report["synthetic"], report["verified_trades"], report["live_authority"]),
                         (True, 0, False))

    def test_same_second_and_month_end(self):
        env = example(credits=[("2026-01-02T01:00:00Z",1), ("2026-01-02T01:00:00Z",74999),
                               ("2026-02-01T00:00:00Z",25000)])
        result = exercise(env)
        self.assertEqual([r["cash"] for r in result["events"]],
                         [7397000, 7895000, 7895001, 7970000, 7995000])
        self.assertEqual([r["reserved"] for r in result["events"]],
                         [100000, 100000, 99999, 25000, 0])
        self.assertEqual([m["refunds"] for m in result["months"]], [75000, 25000])
        self.assertEqual(result["months"][0]["closing_cash"], result["months"][1]["opening_cash"])
        self.assertFalse(result["held"])

    def test_missing_or_partial_never_credits_unpaid(self):
        for amount in (0,1,35077,99999):
            events = [("2026-01-04T00:00:00Z", amount)] if amount else []
            result = exercise(example(credits=events, due_at="2026-01-05T01:00:00Z"))
            self.assertEqual(result["cash"], 7895000+amount)
            self.assertEqual(result["reserved"], 100000-amount)
            self.assertEqual(result["outstanding"], 0)
            self.assertTrue(result["late"] and result["held"])
            self.assertEqual(result["completed"], 1)
            self.assertEqual(result["verified_trades"], 0)

    def test_open_debit_includes_deposit(self):
        report = exercise(example(status="open"))
        self.assertEqual(report["cash"] + report["outstanding"], 8000000)
        self.assertEqual((report["reserved"], report["outstanding"]), (100000,603000))
        self.assertEqual((report["open"],report["completed"],report["held"]),(1,0,True))

    def test_no_deposit(self):
        report = exercise(example(deposit=0))
        self.assertEqual(report["cash"], 7995000)
        self.assertEqual((report["returned"],report["reserved"],report["held"]),(0,0,False))

    def test_due_change_requires_review(self):
        env = example(credits=[])
        before = exercise(env)
        env["claims"][0]["due_at"] = "2026-01-03T00:00:00Z"
        self.assertEqual(compare(before["snapshot"],env)["status"],"review_required")
        self.assertEqual(before["cash"], exercise(env)["cash"])

    def test_snapshot_cannot_backfill(self):
        env = example(credits=[], as_of="2026-01-31T23:59:59Z")
        audit = exercise(env)["snapshot"]
        self.assertEqual(compare(audit, env)["status"],"same")
        self.assertEqual(compare(audit, example())["status"],"advanced")
        altered = example(credits=[("2026-01-31T23:59:59Z", 100000)])
        self.assertEqual(compare(audit, altered)["status"],"review_required")
        self.assertEqual(compare(exercise(example())["snapshot"],env)["status"],"review_required")

    def test_prior_inclusive_sale_cannot_be_wrapped(self):
        env = example()
        case = env["case"]
        row = case["rows"][0]
        rule = case["rule"]
        rule.pop("hash")
        rule["costs"] = "old all-in test"
        rule["hash"] = digest(rule)
        row.update(rule=rule["hash"], after=7995000)
        case["receipts"] = attach(row,100000)
        env["refunds"] = [payment(row,2,"2026-02-01T00:00:00Z",100000)]
        self.assertEqual(engine.exercise(case)["record"]["cash"],7995000)
        with self.assertRaisesRegex(ValueError,"Unmarked"):
            exercise(env)

    def test_builtins_only(self):
        class Substitute(dict):
            def __iter__(self):
                raise AssertionError("Custom iterator must never run")
        circular = {}
        circular["case"] = circular
        for obj in (Substitute(example()), circular, "file.json", {"callback":lambda:0},
                    dict(example(), live_authority=True)):
            with self.assertRaises(ValueError):
                exercise(obj)
