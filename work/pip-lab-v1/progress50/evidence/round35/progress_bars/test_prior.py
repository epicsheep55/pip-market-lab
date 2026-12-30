"""Verify retained evidence only, with all simulated edits confined to memory."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


spec = spec_from_file_location("_prior35", Path(__file__).with_name("prior.py"))
prior = module_from_spec(spec)
spec.loader.exec_module(prior)


class PriorTests(unittest.TestCase):
    def test_reused_status_and_register_without_any_other_input(self):
        seen = set()
        read = Path.read_bytes

        def observe(path):
            key = path.relative_to(prior._ROOT).as_posix()
            self.assertIn(key, prior.SOURCES)
            seen.add(key)
            return read(path)

        with patch.object(Path, "read_bytes", observe):
            result = prior.proof()
        self.assertEqual(seen, set(prior.SOURCES))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual((result["gone"], result["n"]), (1, 4))
        self.assertIsNone(result["accepted_index"])
        self.assertIs(result["live_authority"], False)
        for key in ("accepted_pairs", "verified_trades"):
            self.assertIs(type(result[key]), int)
            self.assertEqual(result[key], 0)

    def test_all_changed_inputs_withheld(self):
        original = Path.read_bytes
        for name in prior.SOURCES:
            def altered(path):
                return original(path) + (b" " if path == prior._ROOT / name else b"")
            with self.subTest(name=name), patch.object(Path, "read_bytes", altered):
                with self.assertRaisesRegex(ValueError, "Changed prior proof"):
                    prior.proof()

    def test_missing_status_is_not_a_zero_result(self):
        original = Path.is_file
        with patch.object(Path, "is_file", lambda p: p != prior._ROOT / prior._BASE and original(p)):
            with self.assertRaisesRegex(ValueError, "Unavailable prior proof"):
                prior.proof()

    def test_cross_references_and_old_claims(self):
        for name, route, key, value in (
                (prior._CHECKS, ("sources",), prior._OPERATOR, "0"*64),
                (prior._CHECKS, (), "synthetic", False),
                (prior._CHECKS, (), "accepted_pairs", False),
                (prior._TESTS, ("sources",), "discovery.py", "0"*64),
                (prior._TESTS, (), "accepted_retained", 1),
                (prior._TESTS, (), "base_sha256", "0"*64),
                (prior._STATUS, (), "accepted_index", 0),
                (prior._STATUS, (), "reviewed_ms", 1),
                (prior._STATUS, (), "gone", 2),
                (prior._BASE, ("steps", 0), "gone", True),
                (prior._BASE, ("sample",), "route_verified", True),
                (prior._CONFIRMATION, (), "confirmed", True),
                (prior._DIAGNOSIS, (), "verified_new_trades", 1)):
            docs = {k: json.loads(prior._read(k)) for k in prior.SOURCES if k.endswith(".json")}
            obj = docs[name]
            for part in route:
                obj = obj[part]
            obj[key] = value
            with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                prior._verify_reports(docs)

    def test_recomputed_status_must_match_retained_status(self):
        changed = prior._status() | {"accepted_index": 0, "gone": 2}
        with patch.object(prior, "_status", return_value=changed), self.assertRaises(ValueError):
            prior.proof()

    def test_no_argument_or_approval_flag(self):
        with self.assertRaises(TypeError):
            prior.proof(approved=True)

    def test_shared_import_names_are_restored(self):
        marker = object()
        original_path = sys.path[:]
        with patch.dict(sys.modules, {"controls.decode": marker}):
            self.assertIsNone(prior.proof()["accepted_index"])
            self.assertIs(sys.modules["controls.decode"], marker)
        self.assertEqual(original_path, sys.path)


if __name__ == "__main__":
    unittest.main()
