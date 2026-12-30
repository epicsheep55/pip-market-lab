"""Offline tests. The staged launch verifier is a stub at its explicit boundary."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from audit_archive import review
import issuer_trial as it


AT = 1_700_000_000
ISSUE = it.STANDARD_ISSUE
DIRECT = ISSUE // 100
SCOPE = dict(mint="A" * 44, pair="B" * 44, quote="C" * 44)


def sample():
    row = dict(mint=SCOPE["mint"], pair=SCOPE["pair"], quote_mint=SCOPE["quote"],
               at=AT, observed_at=AT - 3, dex_id="pumpswap", token_program=it.TOKEN_2022,
               dev_dumps=None, dev_rugs=None, cycle=1, label="EXAMPLE")
    aggregate = dict(**SCOPE, verified=AT - 7, issue=ISSUE, direct=DIRECT, other=0,
                     curve=ISSUE - DIRECT)
    candidate = NS(**row, dev_status=it.NO_PRIOR, dev_prior_launches=0,
                   source="live", creator="synthetic", dev_at=None)
    detected = datetime.fromtimestamp(AT - 400, timezone.utc).isoformat()
    origin = NS(signer="synthetic", slot=10, block_time=AT - 500,
                scope=(*SCOPE.values(), "synthetic-program", detected))
    parsed = NS(**aggregate, proof=origin)
    return row, aggregate, (AT - 7, candidate, parsed)


def series():
    return [dict(**SCOPE, block_time=AT - 130 + i * 60, verified=AT - 126 + i * 60,
                 slot=100 + i, amount=DIRECT, creator_match=True, finalized=True, complete=True)
            for i in range(3)]


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.row, self.aggregate, self.proof = sample()

    def test_archive_never_affirmative_even_when_fresh(self):
        result = it.assess({**self.row, "dev_status": it.NO_PRIOR, "dev_prior_launches": 0,
                            "creator_match": True}, self.aggregate)
        self.assertEqual((result.status, result.direct_bps), ("DESCRIPTIVE_ONLY", 100))
        self.assertEqual(it.assess_retention(self.row, self.aggregate, series()).status,
                         "DESCRIPTIVE_ONLY")

    def test_future_adverse_and_future_favorable_are_invisible(self):
        absent = it.assess(self.row)
        self.assertEqual(absent.status, "UNKNOWN")
        for amount in (1, ISSUE // 2):
            future = dict(self.aggregate, verified=AT + .001, direct=amount, curve=ISSUE - amount)
            self.assertEqual(it.assess(self.row, future), absent)
        self.proof[1].dev_rugs = 1
        self.assertEqual(it.assess(self.row, (AT + 1, *self.proof[1:])), absent)

    def test_threshold_uses_raw_integers(self):
        for direct, status in ((DIRECT - 1, "DESCRIPTIVE_ONLY"), (DIRECT, "DESCRIPTIVE_ONLY"),
                               (DIRECT + 1, "BLOCKED"), (0, "UNKNOWN")):
            record = dict(self.aggregate, direct=direct, curve=ISSUE - direct)
            self.assertEqual(it.assess(self.row, record).status, status)
        self.assertEqual(it.assess(self.row, self.aggregate, cap_bps=99).status, "BLOCKED")
        for limit in (True, 1.0, 0, -1, 101):
            self.assertEqual(it.assess(self.row, self.aggregate, cap_bps=limit).status, "UNKNOWN")

    def test_unexplained_recipient_and_inconsistent_totals(self):
        inconsistent = dict(self.aggregate, other=1)
        self.assertEqual(it.assess(self.row, inconsistent).status, "UNKNOWN")
        inconsistent["curve"] -= 1
        self.assertEqual(it.assess(self.row, inconsistent).status, "BLOCKED")
        for value in (True, -1, None, 2.5, float("nan"), "0", 10**1000):
            self.assertEqual(it.assess(self.row, dict(self.aggregate, direct=value)).status, "UNKNOWN")

    def test_adverse_evidence_precedes_missing_proof(self):
        for fields in (dict(dev_dumps=1), dict(dev_rugs=1), dict(dev_rugs=False),
                       dict(dev_dumps=-1), dict(dev_rugs="0"), dict(creator_match=False),
                       dict(dev_status="unexplained creator token outflow"),
                       dict(dev_status="current mint, creator or token program mismatch")):
            with self.subTest(fields=fields):
                self.assertEqual(it.assess(dict(self.row, **fields)).status, "BLOCKED")

    def test_scope_and_timing(self):
        for fields in (dict(at=True), dict(observed_at=AT - 121), dict(observed_at=AT + 1),
                       dict(at=float("nan")), dict(at=10**1000), dict(mint="D" * 44),
                       dict(pair="E" * 44), dict(quote_mint="F" * 44), dict(dex_id="other"),
                       dict(token_program="legacy"), dict(mint=[])):
            self.assertEqual(it.assess(dict(self.row, **fields), self.aggregate).status, "UNKNOWN")

    def test_no_future_warning_or_malformed_signer_check_can_affect_a_vote(self):
        for fields in (dict(dev_at=AT + 1, dev_dumps=1), dict(observed_at=AT + 1, dev_rugs=1),
                       dict(creator_match=0), dict(creator_match=1)):
            self.assertEqual(it.assess(dict(self.row, **fields), self.aggregate).status, "UNKNOWN")

    def test_audit_deduplication_and_as_of_filter(self):
        first = dict(self.row, cycle=0, at=AT - 10, observed_at=AT - 11)
        missing = dict(self.row, cycle=2, mint="D" * 44)
        future = dict(self.aggregate, verified=AT + 1, direct=1, curve=ISSUE - 1)
        result = review([first, self.row, first, missing], [future, self.aggregate])
        self.assertEqual(result["unique_reviews"], 3)
        self.assertEqual(result["first_receipt_after_review"], 1)
        self.assertEqual(result["no_matching_record"], 1)
        self.assertEqual(result["aggregate_available_at_review"], 1)
        self.assertEqual(result["certified_passes"], 0)
        with self.assertRaises(ValueError):
            review([first, dict(first, dev_dumps=1)], [])


class CertifiedBranchTests(unittest.TestCase):
    def setUp(self):
        self.row, _, self.proof = sample()
        self.candidate, self.parsed = self.proof[1:]
        boundary = patch.object(it, "_screen", return_value="SCREEN_CLEAR")
        self.screen = boundary.start()
        self.addCleanup(boundary.stop)

    def test_first_observed_requires_exact_completed_search(self):
        self.assertEqual(it.assess(self.row, self.proof).status, "PASS")
        self.screen.assert_called_once_with(self.candidate, self.parsed, AT, 100)
        for status, count in (("creator signature check pending", 0), (it.NO_PRIOR, None),
                              (it.NO_PRIOR, False), (it.NO_PRIOR, 1), ("", 0)):
            self.candidate.dev_status, self.candidate.dev_prior_launches = status, count
            self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")

    def test_proof_not_reusable_for_new_observation_or_after_expiry(self):
        self.assertEqual(it.assess(self.row, (AT - 120, *self.proof[1:])).status, "PASS")
        self.assertEqual(it.assess(self.row, (AT - 120.01, *self.proof[1:])).status, "UNKNOWN")
        self.assertEqual(it.assess(dict(self.row, observed_at=AT), self.proof).status, "UNKNOWN")
        self.assertEqual(it.assess(dict(self.row, dev_prior_launches=1), self.proof).status, "UNKNOWN")
        self.parsed.proof.block_time = AT - 1
        self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")

    def test_proof_warnings_even_if_export_silent(self):
        self.candidate.dev_dumps = 1
        self.assertEqual(it.assess(self.row, self.proof).status, "BLOCKED")
        self.candidate.dev_dumps = None
        self.candidate.creator = "other"
        self.assertEqual(it.assess(self.row, self.proof).status, "BLOCKED")
        self.screen.assert_not_called()

    def test_launch_receipt_cannot_predate_detection(self):
        origin = self.parsed.proof
        for detection in (datetime.fromtimestamp(AT - 1, timezone.utc).isoformat(),
                          datetime.fromtimestamp(AT - 501, timezone.utc).isoformat(),
                          "2023-11-14T22:13:16", "-"):
            origin.scope = (*origin.scope[:4], detection)
            self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")
        self.screen.assert_not_called()

    def test_existing_screens_cannot_be_overridden(self):
        for status, expected in (("HISTORY_AVAILABLE", "HISTORY_AVAILABLE"), ("UNKNOWN", "UNKNOWN"),
                                 ("REVIEW", "BLOCKED"), ("BLOCKED", "BLOCKED"), ("NEW", "UNKNOWN")):
            self.screen.return_value = status
            self.assertEqual(it.assess(self.row, self.proof).status, expected)
            self.assertEqual(it.assess_retention(self.row, self.proof, series()).status, expected)
        self.screen.side_effect = ImportError
        self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")

    def test_never_promote_unsupported_zeroes_or_newer_history(self):
        self.candidate.dev_at = AT + 1
        self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")
        self.candidate.dev_at = None
        self.candidate.dev_dumps = self.row["dev_dumps"] = 0
        self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")

    def test_retention_independent_of_first_issue_status(self):
        self.candidate.dev_status = "creator signature check pending"
        self.candidate.dev_prior_launches = None
        self.assertEqual(it.assess(self.row, self.proof).status, "UNKNOWN")
        records = series()
        original = deepcopy(records)
        self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "PASS")
        self.assertEqual(records, original)

    def test_retention_recovery_never_erases_a_reduction(self):
        for amount in (0, DIRECT - 1, DIRECT + 1):
            records = series()
            records[1]["amount"] = amount
            self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "BLOCKED")
        records = series()
        records[2]["amount"] += 1
        self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "UNKNOWN")

    def test_known_outflow_blocks_both_alternatives(self):
        for fields in (dict(amount=0), dict(creator_match=False)):
            records = series()
            records[1].update(fields)
            both = it.evaluate(self.row, self.proof, records)
            self.assertEqual({r.status for r in both.values()}, {"BLOCKED"})
            self.assertEqual(it.assess(self.row, self.proof, snapshots=records).status, "BLOCKED")

    def test_retention_only_sees_verified_past_evidence(self):
        records = series()
        current = it.assess_retention(self.row, self.proof, records)
        records.append(dict(records[-1], amount=0, slot=200, verified=AT + 1, creator_match=False))
        self.assertEqual(it.assess_retention(self.row, self.proof, records), current)
        records[2]["verified"] = AT + 1
        self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "UNKNOWN")

    def test_retention_rejects_unsuitable_samples(self):
        for fields in (dict(complete=False), dict(finalized=False), dict(amount=False),
                       dict(creator_match=1), dict(slot=100), dict(slot=0), dict(verified=AT - 130),
                       dict(block_time=AT + 1), dict(mint="D" * 44), dict(pair="E" * 44),
                       dict(quote="F" * 44), dict(block_time=AT - 129)):
            with self.subTest(fields=fields):
                records = series()
                records[1].update(fields)
                self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "UNKNOWN")
        records = series()
        records[1]["creator_match"] = False
        self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "BLOCKED")

    def test_retention_requires_fresh_spaced_evidence(self):
        stale = [dict(r, verified=r["verified"] - 100, block_time=r["block_time"] - 100)
                 for r in series()]
        short = series()
        short[0]["block_time"] += 1
        for records in (None, [], series()[:2], stale, short, series()[::-1], series() * 2):
            self.assertEqual(it.assess_retention(self.row, self.proof, records).status, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
