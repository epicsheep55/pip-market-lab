"""Synthetic identity tests. Run this file directly with Python 3.12 -B -I -S."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

here = Path(__file__).absolute().parent
sys.path[:0] = [str(here), str(here.parent)]
try:
    from identity import validate
    from common import digest, example_row
finally:
    del sys.path[:2]


REFS = ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref")


def second():
    return dict(example_row(), id="trial-2", signal="2026-01-03T00:00:00Z",
                entry="2026-01-03T01:00:00Z", exit="2026-01-04T01:00:00Z",
                **{k: digest("other-" + k) for k in REFS})


class IdentityTests(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(validate([], []))

    def test_demonstrator_stays_one_row(self):
        rows = [example_row()]
        self.assertIsNone(validate(rows, []))
        self.assertEqual(rows, [example_row()])

    def test_second_team_cannot_append_demonstrator(self):
        first = example_row()
        with self.assertRaises(ValueError):
            validate([first, dict(first)], [])

    def test_new_rows_and_prior_unchanged(self):
        rows, prior = [second()], [example_row()]
        saved = deepcopy((rows, prior))
        self.assertIsNone(validate(rows, prior))
        self.assertEqual((rows, prior), saved)
        self.assertIsNone(validate(prior + rows, []))

    def test_missing_evidence_is_not_an_identity(self):
        missing = dict(entry=None, exit=None, entry_ref=None, exit_ref=None,
                       costs_ref=None, review_ref=None, status="missed")
        self.assertIsNone(validate([dict(example_row(), **missing), dict(second(), **missing)], []))

    def test_attempt_id(self):
        self.check_reuse("id")

    def test_renamed_signal(self):
        self.check_reuse("signal")

    def test_renamed_entry(self):
        self.check_reuse("entry")

    def test_renamed_exit(self):
        self.check_reuse("exit")

    def check_reuse(self, field):
        first = example_row()
        other = dict(second(), rule=digest("different-rule"))
        other[field] = first[field]
        with self.assertRaisesRegex(ValueError, "duplicate " + field):
            validate([first, other], [])
        with self.assertRaisesRegex(ValueError, "duplicate " + field):
            validate([other], [first])

    def test_all_evidence_roles_current_and_archived(self):
        first = example_row()
        for source in REFS:
            for target in REFS:
                with self.subTest(source=source, target=target):
                    other = dict(second(), rule=digest("different-rule"))
                    other[target] = first[source]
                    with self.assertRaisesRegex(ValueError, "duplicate evidence"):
                        validate([first, other], [])
                    with self.assertRaisesRegex(ValueError, "duplicate evidence"):
                        validate([other], [first])

    def test_buy_cannot_be_its_own_review(self):
        first = example_row()
        with self.assertRaisesRegex(ValueError, "duplicate evidence"):
            validate([dict(first, review_ref=first["entry_ref"])], [])

    def test_digest_letter_case_is_irrelevant(self):
        first = example_row()
        with self.assertRaisesRegex(ValueError, "duplicate evidence"):
            validate([dict(second(), signal_ref=first["signal_ref"].upper())], [first])

    def test_duplicates_already_in_history(self):
        with self.assertRaises(ValueError):
            validate([], [example_row(), example_row()])

    def test_unusable_attempt_id(self):
        for bad in (None, "", " ", []):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                validate([dict(example_row(), id=bad)], [])


if __name__ == "__main__":
    unittest.main()
