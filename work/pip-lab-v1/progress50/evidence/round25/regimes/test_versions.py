"""Synthetic tests. Run directly with Python 3.12 -I -S -B."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import digest, example_row, example_rule
from regimes.versions import validate


def freeze(**changes):
    body = example_rule()
    del body["hash"]
    body.update(changes)
    return dict(body, hash=digest(body))


def archive(rule, rows):
    content = dict(rule=rule, rows=rows)
    return dict(content, digest=digest(content))


class Versions(unittest.TestCase):
    def setUp(self):
        self.old = archive(example_rule(), [example_row()])
        self.new = freeze(frozen="2026-01-02T01:00:00Z", start="2026-01-02T01:00:01Z",
                          stop="revised-stop")
        self.row = dict(example_row(), id="trial-2", rule=self.new["hash"],
                        signal="2026-01-03T00:00:00Z", entry="2026-01-03T01:00:00Z",
                        exit="2026-01-04T01:00:00Z")

    def test_first_run_and_empty_record(self):
        self.assertIsNone(validate(example_rule(), [example_row()], []))
        self.assertIsNone(validate(example_rule(), [], []))

    def test_new_rule_preserves_previous_loss(self):
        args = (self.new, [self.row], [self.old])
        saved = deepcopy(args)
        self.assertIsNone(validate(*args))
        self.assertEqual(args, saved)

    def test_changing_any_field_invalidates_old_digest(self):
        for key, value in dict(venue="x", size="x", entry="x", exit="x", stop="x",
                               costs="x", hold_seconds=1, frozen="2025-12-29T00:00:00Z",
                               start="2026-01-01T01:00:00Z", hash="0"*64).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(dict(example_rule(), **{key: value}), [], [])

    def test_missing_extra_or_empty_terms(self):
        for key in ("venue", "size", "entry", "exit", "stop", "costs"):
            missing = example_rule()
            del missing[key]
            for bad in (missing, freeze(**{key: "  "}), freeze(**{key: None})):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    validate(bad, [], [])
        with self.assertRaises(ValueError):
            validate(freeze(extra=True), [], [])

    def test_invalid_holding_interval(self):
        for duration in (0, -1, True, 1.5, "1"):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                validate(freeze(hold_seconds=duration), [], [])

    def test_declaration_must_precede_start(self):
        for stamp in ("2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                validate(freeze(frozen=stamp), [], [])

    def test_strict_utc(self):
        for stamp in ("2025-12-31T23:00:00+00:00", "2025-12-31T23:00:00.0Z",
                      "2025-02-29T00:00:00Z", "2025-12-31T25:00:00Z", None):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                validate(freeze(frozen=stamp), [], [])

    def test_old_row_cannot_count_again(self):
        for row in (example_row(), {}, None):
            with self.subTest(row=type(row)), self.assertRaises(ValueError):
                validate(self.new, [self.row, row], [self.old])

    def test_archive_edit_without_resealing(self):
        self.old["rows"][0]["after"] = 8000000
        saved = deepcopy(self.old)
        with self.assertRaises(ValueError):
            validate(self.new, [], [self.old])
        self.assertEqual(self.old, saved)

    def test_resealed_archive_with_stale_rule_hash(self):
        changed = archive(dict(example_rule(), costs="different"), [example_row()])
        with self.assertRaises(ValueError):
            validate(self.new, [], [changed])

    def test_resealed_archive_with_wrong_row_hash(self):
        changed = archive(example_rule(), [dict(example_row(), rule=self.new["hash"])])
        with self.assertRaises(ValueError):
            validate(self.new, [], [changed])

    def test_same_digest_cannot_restart(self):
        with self.assertRaisesRegex(ValueError, "already archived"):
            validate(example_rule(), [], [self.old])

    def test_changed_rule_cannot_overlap_or_touch_prior_exit(self):
        for start in ("2026-01-02T00:59:59Z", "2026-01-02T01:00:00Z"):
            with self.subTest(start=start), self.assertRaises(ValueError):
                validate(freeze(start=start, venue="different"), [], [self.old])

    def test_non_sale_events_also_extend_archived_window(self):
        boundary = self.new["start"]
        for fields in (dict(status="missed", signal=boundary, entry=None),
                       dict(status="open", entry=boundary),
                       dict(status="open", stop_at=boundary)):
            old_row = dict(example_row(), **fields, exit=None, reason="missing")
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate(self.new, [], [archive(example_rule(), [old_row])])

    def test_next_start_must_follow_all_rows(self):
        later = dict(example_row(), signal="2026-01-03T00:00:00Z",
                     entry=None, exit=None, status="missed", reason="missing")
        with self.assertRaises(ValueError):
            validate(self.new, [], [archive(example_rule(), [later, example_row()])])

    def test_history_must_also_be_in_sequence(self):
        later = archive(self.new, [self.row])
        last = freeze(frozen="2026-01-04T02:00:00Z", start="2026-01-05T00:00:00Z")
        self.assertIsNone(validate(last, [], [self.old, later]))
        with self.assertRaises(ValueError):
            validate(last, [], [later, self.old])

    def test_incomplete_archived_events(self):
        missing = example_row()
        del missing["exit"]
        for row in (missing, dict(example_row(), signal=None), dict(example_row(), entry="bad")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                validate(self.new, [], [archive(example_rule(), [row])])

    def test_malformed_containers(self):
        for args in ((None, [], []), (self.new, None, []), (self.new, [], None),
                     (self.new, [], [{}]), (self.new, [], [None]),
                     (self.new, [], [dict(self.old, rows=None)])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate(*args)


if __name__ == "__main__":
    unittest.main()
