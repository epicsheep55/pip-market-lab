"""Python 3.12 -B -I -S test_audit.py. In-memory tests on public summaries."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


a = run_path(str(Path(__file__).with_name("audit.py")))
docs = {name: a["_read"](name) for name in a["SOURCES"]}


class CounterTests(unittest.TestCase):
    def reject(self, source, path, key, value):
        altered = deepcopy(docs)
        target = altered[a[source]]
        for field in path:
            target = target[field]
        target[key] = value
        with self.assertRaises(ValueError):
            a["_audit"](altered)

    def test_separate_counts_and_conclusions(self):
        r = a["proof"]()
        self.assertEqual(r, json.loads(json.dumps(r, allow_nan=False)))
        self.assertEqual(r["market"], {"gone": 1, "n": 4})
        self.assertEqual(r["rehearsal"], {"gone": 2, "n": 4})
        self.assertEqual(r["fresh"], {"gone": 0, "n": 100})
        self.assertEqual(r["window"], dict(observations=179, preliminary=37,
                                           preliminary_50=18, usable_50=1, qualifying=0))
        self.assertIsNone(r["accepted_index"])
        self.assertEqual(r["accepted_pairs"], 0)
        self.assertIs(r["live_authority"], False)

    def test_rehearsal_or_price_cannot_advance_the_market(self):
        self.reject("_PLAN", ("steps", 0), "gone", 2)
        self.reject("_PLAN", ("steps", 0, "todo", 1), 0, "done")
        self.reject("_PRIOR", (), "accepted_pairs", 1)
        note = docs[a["_PRACTICE"]].replace("**Unknown.**", "**Pass.**")
        with self.assertRaises(ValueError):
            a["_rehearsal"](note)

    def test_no_accepted_first_row(self):
        for field, value in (("first", 0), ("qualified", [0]), ("first_usable", True),
                             ("first_50", 0), ("verified_trades", False), ("live_authority", 0)):
            with self.subTest(field=field):
                self.reject("_RESULT", (), field, value)
        self.reject("_RESULT", ("coverage",), "ok", False)
        self.reject("_RESULT", ("guard50",), "approved", 1)
        self.reject("_RESULT", ("sizes", "500000"), "rows", 37)

    def test_proof_has_all_mandatory_requirements(self):
        required = docs[a["_TERMS"]]["requirements"]["2"]
        for key in required:
            with self.subTest(key=key):
                self.reject("_TERMS", ("requirements",), "2", [k for k in required if k != key])
        next_proof = a["proof"]()["next_proof"]
        for text in ("first qualifying", "distinct pool", "90 seconds at scan and review",
                     "Migration", "Rug Guard", "Macro Chief", "no veto", "expired first match"):
            self.assertIn(text, next_proof)

    def test_no_paper_trade_credit(self):
        self.reject("_PLAN", ("steps", 3), "gone", 1)
        self.reject("_PRIOR", (), "verified_trades", 1)
        self.reject("_TERMS", ("profile_boundary",), "transferable", True)
        self.reject("_RESULT", (), "verified_trades", 1)

    def test_reject_incomplete_or_changed_review(self):
        self.reject("_TESTS", (), "status", "0"*64)
        with self.assertRaises(ValueError):
            a["_audit"](docs | {a["_WINDOW"]: "no reviewed result"})
        with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            a["proof"]()
        with patch.object(Path, "is_file", return_value=False), self.assertRaises(ValueError):
            a["proof"]()


if __name__ == "__main__":
    unittest.main()
