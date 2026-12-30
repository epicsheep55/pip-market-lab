"""Mutations here only change in-memory copies of four published summaries."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


a = SimpleNamespace(**run_path(str(Path(__file__).with_name("audit.py"))))


class Capability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = [a._read(key) for key in (a.MARKET, a.EXAMPLE, a.SAVED, a.PUBLISHED)]

    def test_publication_limits(self):
        report = json.loads(json.dumps(a.proof()))
        self.assertEqual(report["market_checks"], [1, 4])
        self.assertEqual(report["verified_trades"], 0)
        self.assertEqual(report["official_credit"], 0)
        self.assertIs(report["live_authority"], False)
        self.assertIs(report["synthetic"]["trusted"], False)
        self.assertEqual(report["summary"]["all"]["rows"], 60)
        self.assertEqual(report["summary"]["exact_50c"]["rows"], 19)
        self.assertEqual(report["summary"]["exact_50c"]["approved"], 0)
        self.assertIn("independent reviewer", report["fresh_required"]["next"])

    def test_changed_publication(self):
        with patch.object(Path, "read_bytes", return_value=b"{}"):
            for key in a.SOURCES:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Changed"):
                    a._read(key)

    def reject(self, path, value):
        documents = deepcopy(self.sources)
        target = documents
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with self.subTest(path=path, value=value), self.assertRaises(ValueError):
            a._compare(*documents)

    def test_false_reconciliation(self):
        self.reject((3, "saved_reviews", "repeats"), 37)
        self.reject((3, "subset", "reviews_50"), 60)
        self.reject((2, "qualification", "exact50", "approved"), 3)
        self.reject((2, "qualification", "first"), 0)
        self.reject((2, "lost_rows"), 1)

    def test_attestations_are_limited(self):
        self.reject((2, "operator_attestations_only"), [])
        self.reject((2, "all_original_ids_once_per_view"), 1)
        self.reject((2, "independent_saved_first"), False)

    def test_no_credit_or_authority(self):
        self.reject((3, "steps", 0, 0), 2)
        self.reject((3, "steps", 3, 0), 1)
        self.reject((3, "verified_trades"), False)
        self.reject((2, "qualification", "official_credit"), 1)
        self.reject((2, "live_authority"), 0)
        self.reject((3, "live_authority"), True)

    def test_missing_original_or_reclassified_example(self):
        self.reject((0,), self.sources[0].replace("first original", "any saved"))
        self.reject((1,), self.sources[1].replace("is invented.", "is authenticated."))
        self.reject((1,), self.sources[1].replace("cannot be inferred", "can be inferred"))


if __name__ == "__main__":
    unittest.main()
