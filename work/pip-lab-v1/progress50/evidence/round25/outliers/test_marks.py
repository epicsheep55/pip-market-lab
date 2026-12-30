"""Synthetic tests only. Run with Python 3.12 -B test_marks.py."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import digest, example_row
from outliers.marks import report


def record(statuses):
    rows = []
    cash = 8_000_000
    for i, status in enumerate(statuses):
        day = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=2*i)
        def at(h):
            return (day + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        row = example_row()
        row.update(id=f"trial-{i}", signal=at(0), entry=at(1), exit=at(25),
                   before=cash, after_entry=cash-500_000, after=cash-5_000, status=status)
        for key in ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref"):
            row[key] = digest([i,key])
        if status == "missed":
            row.update(entry=None, entry_ref=None, after_entry=None, costs_ref=None)
        if status in ("open", "missed"):
            row.update(reason="unavailable", exit=None, exit_ref=None,
                       after=cash if status == "missed" else row["after_entry"])
        rows.append(row)
        cash = row["after"]
    return rows


def checked(rows, mark=10):
    return dict(mark=mark, checked=True, digest=digest(rows))


class Marks(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(report([], []), [
            dict(mark=m, reached=False, reviewed=False, digest=None) for m in (10,25,50,100)
        ])

    def test_misses_and_an_open_debit_never_make_ten(self):
        rows = record(["closed"]*9 + ["missed"]*100 + ["open"])
        self.assertEqual(report(rows, [checked(rows)]), report([], []))

    def test_losing_sales_count_once_at_exact_boundaries(self):
        rows = record(["closed"]*101)
        for n in (1,9,10,11,24,25,26,49,50,51,99,100,101):
            with self.subTest(n=n):
                expected = [dict(mark=m, reached=n>=m, reviewed=False,
                                 digest=digest(rows[:m]) if n>=m else None)
                            for m in (10,25,50,100)]
                self.assertEqual(report(rows[:n], []), expected)

    def test_all_attempts_included_at_actual_boundary(self):
        # Test binding in isolation, even for an open attempt an outer audit might bar.
        rows = record(["missed","open"] + ["closed"]*10 + ["missed"])
        first = report(rows, [checked(rows[:12])])[0]
        self.assertTrue(first["reviewed"])
        self.assertEqual(first["digest"], digest(rows[:12]))
        self.assertFalse(report(rows, [checked(rows[2:12])])[0]["reviewed"])
        self.assertFalse(report(rows, [checked(rows)])[0]["reviewed"])

    def test_appending_never_changes_earlier_receipt(self):
        rows = record(["closed"]*10 + ["missed"] + ["closed"]*15)
        reviews = [checked(rows[:10])]
        self.assertEqual(report(rows[:10],reviews)[0], report(rows,reviews)[0])
        self.assertTrue(report(rows,reviews)[1]["reached"])
        self.assertFalse(report(rows,reviews)[1]["reviewed"])

    def test_signals_during_final_hold_and_at_exit_bind_but_later_misses_do_not(self):
        rows = record(["closed"]*10 + ["missed"]*3)
        sale = rows[9]
        sale.update(signal="2026-01-19T00:00:00Z", entry="2026-01-19T01:00:00Z",
                    exit="2026-01-20T01:00:00Z")
        rows[10]["signal"] = "2026-01-20T00:59:59Z"
        rows[11]["signal"] = sale["exit"]
        rows[12]["signal"] = "2026-01-20T01:00:01Z"
        approval = checked(rows[:12])
        self.assertTrue(report(rows,[approval])[0]["reviewed"])
        self.assertFalse(report(rows,[checked(rows[:10])])[0]["reviewed"])
        for index in (10,11,12):
            with self.subTest(index=index):
                changed = deepcopy(rows)
                changed[index]["reason"] = "corrected"
                self.assertEqual(report(changed,[approval])[0]["reviewed"], index == 12)

    def test_timestamp_free_fixture_keeps_closed_row_boundary(self):
        rows = [dict(id=str(i), status="closed" if i<10 else "missed") for i in range(11)]
        self.assertTrue(report(rows,[checked(rows[:10])])[0]["reviewed"])

    def test_changed_missing_or_open_reason_invalidates(self):
        for status in ("missed","open"):
            rows = record([status] + ["closed"]*10)
            approval = checked(rows)
            rows[0]["reason"] = "corrected"
            self.assertFalse(report(rows,[approval])[0]["reviewed"])

    def test_boundary_edit_invalidates_this_and_later_only(self):
        rows = record(["closed"]*100)
        reviews = [checked(rows[:m],m) for m in (10,25,50,100)]
        self.assertTrue(all(item["reviewed"] for item in report(rows,reviews)))
        rows[24]["costs_ref"] = digest("revised")
        self.assertEqual([item["reviewed"] for item in report(rows,reviews)],
                         [True,False,False,False])

    def test_new_rule_does_not_inherit_review(self):
        rows = record(["closed"]*10)
        old = checked(rows)
        for r in rows:
            r["rule"] = digest("next")
        self.assertFalse(report(rows,[old])[0]["reviewed"])

    def test_receipt_must_match_type_target_and_digest(self):
        rows = record(["closed"]*10)
        correct = checked(rows)
        invalid = [dict(correct, **change) for change in (
            dict(checked=False),dict(checked=1),dict(mark=10.0),dict(mark="10"),
            dict(mark=25),dict(digest=None),dict(digest=digest([])))]
        self.assertFalse(any(r["reviewed"] for r in report(rows, invalid)))

    def test_duplicate_receipts_do_not_advance_audit_or_mutate_inputs(self):
        rows = record(["closed"]*25)
        reviews = [checked(rows[:10])]*3
        snapshot = deepcopy((rows, reviews))
        self.assertEqual(sum(r["reviewed"] for r in report(rows,reviews)), 0)
        self.assertEqual((rows,reviews),snapshot)

    def test_revocation_in_either_order_blocks_only_that_mark(self):
        rows = record(["closed"]*50)
        approval = checked(rows[:25],25)
        revoked = dict(approval,checked=False)
        for pair in ([approval,revoked], [revoked,approval]):
            with self.subTest(approval_first=pair[0]["checked"]):
                result = report(rows,[checked(rows[:10]), *pair, checked(rows,50)])
                self.assertEqual([r["reviewed"] for r in result], [True,False,True,False])
                self.assertTrue(result[1]["reached"])
                self.assertEqual(result[1]["digest"],approval["digest"])

    def test_invalid_marks_do_not_conflict_with_a_valid_submission(self):
        rows = record(["closed"]*10)
        approval = checked(rows)
        invalid = [dict(approval,mark=m,checked=False) for m in (None,"10",10.0,False,11,[])]
        self.assertTrue(report(rows,[{},None,*invalid,approval])[0]["reviewed"])

    def test_duplicate_observation_is_rejected(self):
        rows = record(["closed"]*9)
        with self.assertRaises(ValueError):
            report(rows + [rows[-1]], [])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            report(record(["unknown"]), [])


if __name__ == "__main__":
    unittest.main()
