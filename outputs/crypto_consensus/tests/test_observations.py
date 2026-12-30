"""Synthetic, temporary public decision journals only. No scanner or network."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.models import AGENTS, MAX_AGE
from core.storage import fingerprint
from dashboard import observations as view

NOW = 1_798_000_000
T = NOW - 7200
MINT, POOL, OTHER = "A" * 43, "B" * 43, "C" * 43


def decision(at=T, price=2.0, mint=MINT, pool=POOL, market=7, wallets=0, veto=False):
    # Keep both safety checks affirmative unless specifically testing a veto.
    execution = ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER")
    order = ["RUG_GUARD", "MACRO_CHIEF"] + [a for a in AGENTS
                                            if a not in ("RUG_GUARD", "MACRO_CHIEF", *execution)]
    support = set(order[:market]) | set(execution[:wallets])
    if veto:
        support.discard("RUG_GUARD")
    votes = [{"agent": a, "vote": "YES" if a in support else "NO",
              "confidence": 50, "reason": "private fixture text"} for a in AGENTS]
    evidence = {"source": "live", "mint": mint, "pair": pool, "price": price,
                "observed_at": at, "symbol": "TEST", "creator": "private field"}
    return {"event": "skip", "mode": "live", "source": "live", "at": at + 2,
            "symbol": "TEST", "price": price, "mint": mint, "yes": len(support),
            "votes": votes, "faults": [], "vetoes": ["RUG_GUARD"] if veto else [],
            "evidence": evidence, "evidence_hash": fingerprint(evidence)}


def encoded(record):
    return json.dumps(record, separators=(",", ":")).encode()


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, *rows, part=""):
        path = self.root / f"decisions{part}.jsonl"
        path.write_bytes(b"".join((r if isinstance(r, bytes) else encoded(r)) + b"\n" for r in rows))
        return path

    def snapshot(self, now=NOW):
        return view.observations(self.root, now)

    def test_empty_and_unrelated_files_are_untouched(self):
        self.write(decision(), part=".4")
        (self.root / "other.jsonl").write_bytes(encoded(decision()))
        before = set(self.root.iterdir())
        self.assertEqual(self.snapshot(), {"as_of": NOW, "reviews": 0, "qualified": 0,
                                          "followed": 0, "rows": [], "truncated": False})
        self.assertEqual(before, set(self.root.iterdir()))

    def test_first_screen_only_with_negative_and_positive_followups(self):
        # The largest price is in the middle and must never replace first or last.
        self.write(decision(T - 500, market=6, wallets=3), decision(T, 2, market=7, wallets=2),
                   decision(T + 60, 1.5, market=9, veto=True), decision(T + 800, 20, market=9),
                   decision(T + 3600, 2.5, market=3), decision(T + 3601, 60))
        got = self.snapshot()
        self.assertEqual((got["reviews"], got["qualified"], got["followed"]), (6, 1, 1))
        self.assertEqual(got["rows"], [{
            "symbol": "TEST", "mint": MINT, "at": T, "price": 2,
            "yes": 9, "market_yes": 7, "samples": 3,
            "first": {"seconds": 60, "price": 1.5, "change_pct": -25},
            "last": {"seconds": 3600, "price": 2.5, "change_pct": 25}}])

    def test_legacy_decisions_are_neither_anchors_nor_later_observations(self):
        legacy = decision(T, 1.5)
        next_legacy = decision(T + 180, 10)
        for row in (legacy, next_legacy):
            for vote in row["votes"]:
                vote["agent"] = {"X_SENTIMENT": "SOCIAL_SENTIMENT", "MIGRATION": "TECH_SETUP",
                                 "TG_SCANNER": "SCOUT"}.get(vote["agent"], vote["agent"])
        self.write(legacy, decision(T + 60, 2), next_legacy, dict(decision(T + 240, 8), votes=None))
        data = self.snapshot()
        self.assertEqual((data["reviews"], data["qualified"], data["followed"]), (1, 1, 0))
        self.assertEqual(data["rows"][0]["at"], T + 60)

    def test_observation_time_controls_window_no_interpolation_or_pool_change(self):
        self.write(decision(), decision(T + 59.99, 7), decision(T + 90, 3, pool=OTHER),
                   decision(T + 300, 2.5, mint=OTHER, market=6), decision(T + 3600.01, 4))
        got = self.snapshot()
        self.assertEqual((got["qualified"], got["followed"]), (1, 0))
        row, = got["rows"]
        self.assertEqual((row["samples"], row["first"], row["last"]), (0, None, None))

    def test_valid_quote_cannot_predate_the_review_of_its_anchor(self):
        self.write(dict(decision(), at=T + MAX_AGE), decision(T + 90, 4),
                   decision(T + 121, 1.75))
        row, = self.snapshot()["rows"]
        self.assertEqual(row["first"], row["last"])
        self.assertEqual(row["first"]["seconds"], 121)
        self.assertEqual(row["samples"], 1)

    def test_repeat_and_conflicting_quotes_across_segments(self):
        # Later segments can contain fresher votes for the identical price snapshot.
        self.write(decision(T + 400, 100), decision(T + 200, 2.5), decision(T + 200, 2.5))
        self.write(decision(T + 400, 5), decision(T, market=8), part=".1")
        self.write(decision(T, market=6), decision(T + 60, 2), part=".2")
        got = self.snapshot()
        self.assertEqual((got["reviews"], got["qualified"]), (3, 1))
        row, = got["rows"]
        self.assertEqual((row["samples"], row["market_yes"]), (2, 8))
        self.assertEqual((row["first"]["seconds"], row["last"]["seconds"]), (60, 200))
        self.assertEqual(row["first"]["change_pct"], 0)

    def test_rolling_day_and_retention_bound(self):
        cutoff = NOW - 86400
        self.write(decision(cutoff - .1), decision(cutoff), part=".3")
        self.write(decision(cutoff + 60, 1.5), part=".2")
        self.write(decision(NOW - 90, 7))
        got = self.snapshot()
        self.assertFalse(got["truncated"])
        self.assertEqual(got["reviews"], 3)
        self.assertEqual(got["rows"][0]["at"], cutoff)
        self.write(decision(cutoff + 1), part=".3")
        self.assertTrue(self.snapshot()["truncated"])
        # Once both earlier observations leave the rolling day, re-anchor.
        self.assertEqual(self.snapshot(NOW + 61)["rows"][0]["at"], NOW - 90)

    def test_latest_eight_order_does_not_change_full_counts(self):
        names = [letter * 43 for letter in "DEFGHJKLMN"]
        self.write(*(decision(T + i, mint=m) for i, m in enumerate(names)),
                   decision(T + 600, mint=names[0]), decision(T + 900, mint=names[1]))
        result = self.snapshot()
        self.assertEqual((result["reviews"], result["qualified"], result["followed"]), (12, 10, 2))
        self.assertEqual([row["mint"] for row in result["rows"]], list(reversed(names[-8:])))
        self.assertFalse(any(r["samples"] for r in result["rows"]))

    def test_malformed_votes_faults_vetoes_and_false_totals_never_qualify(self):
        incomplete = decision()
        incomplete["votes"].pop()
        duplicate = decision()
        duplicate["votes"][0] = duplicate["votes"][1]
        missing = decision()
        del missing["faults"]
        for item in [incomplete, duplicate, missing, decision(market=9, veto=True),
                     dict(decision(market=9, veto=True), vetoes=[]),
                     dict(decision(), faults=["timeout"]), dict(decision(), yes=12),
                     dict(decision(), yes=True), dict(decision(), votes=None),
                     dict(decision(market=6, wallets=3), approved=True)]:
            with self.subTest(reason=item.get("yes")):
                self.write(item)
                self.assertEqual(self.snapshot()["qualified"], 0)

    def test_source_integrity_freshness_and_matching_fields(self):
        sample = decision()
        def changed(**changes):
            ev = dict(sample["evidence"], **changes)
            return dict(sample, evidence=ev, evidence_hash=fingerprint(ev))
        self.write(dict(sample, mode="mock"), dict(sample, event="preview"),
                   dict(sample, source="mock"), changed(source="mock"),
                   dict(sample, event="exit"), dict(sample, mint=OTHER),
                   dict(sample, pair=OTHER), changed(pair="unsafe"), changed(pair=MINT),
                   dict(sample, price=2.001), dict(sample, price=True), changed(price=3),
                   decision(NOW + 1), dict(sample, at=NOW + 1), changed(observed_at=T + 3),
                   changed(observed_at=True), dict(sample, at=T + MAX_AGE + .0001),
                   decision(mint="0" * 43), dict(sample, evidence_hash="misbound"),
                   dict(sample, evidence=[]), dict(sample, at=float("inf")),
                   dict(sample, price=float("nan")), decision(price=0), decision(price=-1))
        self.assertEqual(self.snapshot()["reviews"], 0)

    def test_invalid_or_torn_lines_do_not_mask_complete_decisions(self):
        duplicate = b'{"source":"mock",' + encoded(decision(T + 10))[1:]
        path = self.write(b"[", b"null", b"\xff", duplicate, b"x" * (view._MAX_LINE + 1), decision())
        with path.open("ab") as handle:
            handle.write(b'{"at":12')
        self.assertEqual(self.snapshot()["reviews"], 1)

    def test_no_private_fields_or_untrusted_symbols(self):
        row = decision()
        row["evidence"]["symbol"] = row["symbol"] = "<script>private</script>"
        row["evidence_hash"] = fingerprint(row["evidence"])
        row.update(private="private fields", wallet="private wallet", plan={"secret": "private input"})
        self.write(row, decision(T + 90, 2.000001))
        result = self.snapshot()
        payload = json.dumps(result, allow_nan=False)
        self.assertNotIn("private", payload)
        self.assertNotIn("script", payload)
        self.assertNotIn(POOL, payload)
        self.assertEqual(result["rows"][0]["symbol"], MINT[:7])
        self.assertAlmostEqual(result["rows"][0]["first"]["change_pct"], .00005)
        self.assertLess(len(payload), 600)

    def test_bounded_segment_tail_and_handles_closed_before_parsing(self):
        unit = len(encoded(decision())) + 30
        for i, suffix in enumerate(("", ".1", ".2", ".3")):
            self.write(b"x" * (unit + 100), decision(T + i * 100), part=suffix)
        handles, original, loads = [], Path.open, json.loads

        def spy(path, *args, **kwargs):
            f = original(path, *args, **kwargs)
            handles.append(f)
            return f

        def check(*args, **kwargs):
            self.assertTrue(handles and all(f.closed for f in handles))
            return loads(*args, **kwargs)

        with patch.object(view, "_SEGMENT", unit), patch.object(Path, "open", spy), \
                patch.object(view.json, "loads", check):
            result = self.snapshot()
        self.assertEqual(len(handles), 4)
        self.assertEqual(result["reviews"], 4)
        self.assertTrue(result["truncated"])
        self.assertEqual(view._SEGMENT * 4, 32 * 1024 * 1024)
