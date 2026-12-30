"""PIP-622. Local synthetic controls only. No scanner or release imports."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
SAVED = HERE.parents[2] / "progress50/evidence/round29"
sys.path.insert(0, str(HERE))
try:
    import independent as reader
finally:
    sys.path.pop(0)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class TestReader(unittest.TestCase):
    def setUp(self):
        self.raw = (SAVED / "SyntheticSnapshot.json").read_bytes()
        self.original = json.loads(self.raw)
        self.doc = deepcopy(self.original)
        self.doc["end_ms"] = 160000
        self.doc["captured_ms"] = 161000
        self.doc["rows"][1].update(cycle=10, at_ms=159000, market_ms=158000,
                                   migration_ms=157000)

    def check(self, doc=None, now=162000):
        return reader.verify(encode(self.doc if doc is None else doc), now, synthetic=True)

    def test_saved_review_and_narrower_window(self):
        expected = json.loads((SAVED / "SyntheticReview.json").read_bytes())
        self.assertEqual(reader._review(self.original, sha256(self.raw).hexdigest(), 201000), expected)
        # The historical example used 69 seconds and two cycles.
        with self.assertRaises(ValueError):
            reader.verify(self.raw, 201000, synthetic=True)
        expected.update(reviewed_ms=162000, snapshot_sha256=sha256(encode(self.doc)).hexdigest())
        self.assertEqual(self.check(), expected)

    def test_exact_bytes(self):
        first = self.check()
        raw = encode(self.doc) + b"\n"
        second = reader.verify(raw, 162000, synthetic=True)
        self.assertNotEqual(first["snapshot_sha256"], second["snapshot_sha256"])
        self.assertEqual(sha256(raw).hexdigest(), second["snapshot_sha256"])

    def test_earlier_reject_then_two_hits(self):
        a, b = self.doc["rows"]
        bad = dict(a, asset=5, pool=6, veto=True)
        self.doc["rows"] = [bad, dict(a, i=1), dict(b, i=2)]
        self.assertEqual(self.check()["matching"], [1, 2])
        self.assertEqual(self.check()["rejected"], 1)
        self.assertEqual(self.check()["accepted_index"], 1)
        self.assertEqual(self.check()["asset"], a["asset"])

    def test_timing_boundary_and_no_substitution(self):
        for source in ("market_ms", "migration_ms"):
            doc = deepcopy(self.doc)
            doc["rows"][0].update(market_ms=139000, migration_ms=139000)
            doc["rows"][0][source] = 138000
            self.assertEqual(self.check(doc, 228000)["accepted_index"], 0)
            late = self.check(doc, 228001)
            self.assertEqual(late["matching"], [0, 1])
            self.assertEqual(late["first"], 0)
            self.assertTrue(late["expired"])
            self.assertEqual(late["rejected"], 0)
            self.assertTrue(all(late[k] is None for k in
                ("asset", "pool", "cycle", "at_ms", "accepted_index")))

    def test_valid_refusals(self):
        for key, value in [("dex", "other"), ("source", False), ("confirmed", False),
                           ("same_pool", False), ("same_mint", False), ("covered", False),
                           ("veto", True), ("market_ms", 49999), ("migration_ms", 49999),
                           ("market_ms", 140001), ("migration_ms", 140001),
                           ("market_ms", None), ("migration_ms", None)]:
            doc = deepcopy(self.doc)
            doc["rows"][0][key] = value
            out = self.check(doc)
            self.assertEqual((out["first"], out["accepted_index"], out["rejected"]), (1, 1, 1))
        for role in range(3):
            for value in ("NO", "ABSTAIN"):
                doc = deepcopy(self.doc)
                for r in doc["rows"]:
                    r["votes"][role]["vote"] = value
                out = self.check(doc)
                self.assertEqual(out["matching"], [])
                self.assertIsNone(out["first"])
                self.assertIsNone(out["accepted_index"])
                self.assertFalse(out["expired"])

    def test_clock_order_and_type(self):
        self.assertEqual(self.check(now=161000)["accepted_index"], 0)
        for now in (160999, 0, True, 162000., 2**53, None):
            with self.assertRaises(ValueError):
                self.check(now=now)
        for key, value in [("start_ms", 130001), ("end_ms", 160001), ("captured_ms", 159999),
                           ("rows", []), ("rows", None), ("extra", False), ("unreadable", 1),
                           ("unreadable", False), ("complete", 1), ("reference_only", False),
                           ("no_rotation", False), ("disarmed_before", False), ("disarmed_after", False)]:
            with self.assertRaises(ValueError):
                self.check(dict(self.doc, **{key: value}))
        with self.assertRaises(ValueError):
            self.check(dict(self.doc, rows=self.doc["rows"] * 2))

    def test_malformed_later_row_still_invalidates(self):
        for key, value in [("at_ms", 139999), ("at_ms", 160000), ("i", True), ("i", 0),
                           ("pool", 1), ("pool", 2), ("pool", 3), ("asset", 2), ("asset", 1),
                           ("cycle", 11), ("cycle", False), ("dex", " pumpswap"),
                           ("dex", "\u200bpumpswap"), ("same_mint", 1), ("extra", None),
                           ("market_ms", 0), ("migration_ms", 2**53), ("votes", []), ("veto", 0)]:
            doc = deepcopy(self.doc)
            doc["rows"][1][key] = value
            with self.assertRaises(ValueError):
                self.check(doc)
        for key, value in [("agent", "MIGRATION"), ("agent", []), ("vote", "Y"), ("extra", 1)]:
            doc = deepcopy(self.doc)
            doc["rows"][1]["votes"][2][key] = value
            with self.assertRaises(ValueError):
                self.check(doc)

    def test_kind_and_historical_guard(self):
        for synthetic in (False, None, 1):
            with self.assertRaises(ValueError):
                reader.verify(encode(self.doc), 162000, synthetic=synthetic)
        with self.assertRaises(ValueError):
            reader.verify(encode(dict(self.doc, kind="retained")), 162000, synthetic=False)

    def test_malformed_bytes(self):
        good = encode(self.doc)
        for raw in (bytearray(good), good.decode(), b"", b"\xff", b"{}", b"[]",
                    good + b" " * (2**20), b"[" * 80 + b"]" * 80,
                    good.replace(b'"asset":1', b'"asset":1,"asset":1'),
                    good.replace(b'"asset":1', b'"asset":NaN'),
                    good.replace(b'"asset":1', b'"asset":1.0')):
            with self.assertRaises(ValueError):
                reader.verify(raw, 162000, synthetic=True)


if __name__ == "__main__":
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        raise SystemExit("Use Python 3.12 -B -I -S")
    unittest.main()
