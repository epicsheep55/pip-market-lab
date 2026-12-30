"""Scheduling after missing safety reports. All inputs are synthetic and in memory."""
from dataclasses import asdict, replace
import json
from unittest import TestCase

from agents.common import vote
from agents.proof import recent_sale
from agents.risk import rug_issues
from agents.strength import MARKET, ORIGINAL
from core.models import AGENTS, Candidate
from core.voting_engine import tally
from data.feeds import _rotate
from data.review_memory import remember
from live.tokens import USDC


NOW = 10_000


class OutageMemory(TestCase):
    def row(self, at, *, timeout=True, market=False, adverse=False):
        token = Candidate("test-mint", "TEST", 1.0, at, pair="test-pool", dex_id="raydium",
                          quote_mint=USDC, age_minutes=60, liquidity_usd=50_000,
                          volume_5m=1_800, volume_windows=4, volume_median_5m=1_000,
                          buys_5m=16, sells_5m=8, change_5m=3)
        if timeout:
            token = replace(token, notes=("RugCheck: ConnectTimeout",))
        else:
            token = replace(token, audit_at=at, contract_safe=True, mint_disabled=True,
                            freeze_disabled=True, top10_pct=30, largest_pct=25 if adverse else 4,
                            lp_locked_pct=100, creator="test-creator", seller_wallets=1,
                            flow_at=at, sale_at=at-2)
        yes = {"POSITION_SIZER"} if timeout or adverse else {"POSITION_SIZER", "RUG_GUARD"}
        decision = tally([vote(name, name in yes, 50, "synthetic") for name in AGENTS])
        self.assertFalse(decision.faults or decision.approved)
        record = dict(at=at, mint=token.mint, source=token.source, event="skip", entered=False,
                      roster=MARKET if market else ORIGINAL, reference_only=not market,
                      evidence=asdict(token), votes=decision.votes, yes=decision.yes,
                      approved=decision.approved, faults=decision.faults, vetoes=decision.vetoes)
        return json.loads(json.dumps(record, allow_nan=False))

    def test_no_repeat_delay_when_reports_return(self):
        history = {}
        for at in (NOW-90, NOW-45):
            row = self.row(at)
            self.assertIn("RUG_GUARD", row["vetoes"])
            self.assertIn("missing/stale audit", rug_issues(Candidate(**row["evidence"]), at))
            remember(history, row, at)
        recovered = Candidate(**self.row(NOW, timeout=False)["evidence"])
        self.assertFalse(rug_issues(recovered, NOW))
        self.assertTrue(recent_sale(recovered, NOW))
        pool = [recovered] + [replace(recovered, mint=f"rival{i}", pair=f"pool{i}") for i in range(3)]
        self.assertEqual(_rotate(pool, 3, history, (), NOW), (pool, 0))
        self.assertEqual(history, {})

    def test_market_roster_does_not_create_original_hints(self):
        history = {}
        for at, timeout in ((NOW-90, True), (NOW-45, True), (NOW, False)):
            remember(history, self.row(at, timeout=timeout, market=True), at)
            self.assertEqual(history, {})

    def test_normal_rejections_still_repeat_across_timeout(self):
        history = {}
        for at, timeout in ((NOW-90, False), (NOW-45, True), (NOW, False)):
            remember(history, self.row(at, timeout=timeout), at)
        hint, = history.values()
        self.assertTrue(hint.repeated)
        self.assertEqual(hint.at, NOW)

    def test_report_timeout_keeps_original_ownership_clock(self):
        history = {}
        remember(history, self.row(NOW, timeout=False, adverse=True), NOW)
        prior, = history.values()
        self.assertEqual(prior.reason, "ownership or lock")
        remember(history, self.row(NOW+60), NOW+60)
        retained, = history.values()
        self.assertEqual(retained, prior)
        for age, expected in ((300, 2), (301, 0)):
            current = Candidate(**self.row(NOW+age, timeout=False)["evidence"])
            self.assertEqual(retained.penalty(current, NOW+age), expected)

    def test_timeout_exception_requires_consistent_veto_and_clear_evidence(self):
        for case, changes in (("extra veto", {}), ("contract", {"contract_safe": False}),
                              ("migration", {"migration_verified": False}),
                              ("deployer", {"dev_rugs": 1})):
            with self.subTest(case=case):
                row = self.row(NOW)
                if case == "extra veto":
                    row["vetoes"].append("POSITION_SIZER")
                row["evidence"].update(changes)
                history = {}
                remember(history, row, NOW)
                retained, = history.values()
                self.assertEqual(retained.reason, "three missing signals")
