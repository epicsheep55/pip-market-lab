"""Offline acceptance tests across evidence, sizing, public quotes and all 12 voters."""
from __future__ import annotations

import os
import time
import unittest
from dataclasses import replace
from email.utils import formatdate
from unittest.mock import patch

import httpx

from agents.registry import VOTERS
from agents.trade import make_plan
from core.evidence_status import describe, source_summary
from core.pipeline import x_priority
from core.models import AGENTS, APPROVALS, ROLE_NAMES, VETOES
from core.voting_engine import VotingEngine
from data import entry_quotes
from data.mock import strong
from live.tokens import WSOL
from tests.test_entry_quotes import MIN_TOKENS, POOL, TOKEN, _response


NOW = 1_800_000_000
SOCIAL = {"X_SENTIMENT", "TG_SCANNER"}
EXPECTED = (
    "Smart Money", "Dev Check", "Rug Filter", "X Sentiment",
    "Volume Flow", "Liq Hunter", "TG Scanner", "Migration",
    "Size Calc", "Sniper", "Exit Manager", "Risk Gate",
)


class TwelveRoles(unittest.IsolatedAsyncioTestCase):
    def test_one_free_x_slot_favors_validated_quotes_without_changing_scan_order(self):
        book = {"equity": 10, "cash": 10, "positions": []}
        good = replace(strong(NOW), source="live")
        slow = replace(good, quote_at=NOW - 61)
        over = replace(good, impact_pct=3)
        blocked = [strong(NOW), slow, replace(good, dev_rugs=1),
                   replace(good, quote_pool="other"), replace(good, migration_verified=False),
                   replace(good, entry_quote_raw=1), replace(good, quote_full=False)]
        self.assertIsNone(x_priority(blocked, book, NOW))
        self.assertIsNone(x_priority([good], {}, NOW))
        batch = [over, *blocked, good, replace(good, seller_wallets=0)]
        original = tuple(batch)
        self.assertEqual(x_priority(batch, book, NOW), len(batch) - 2)
        self.assertEqual(tuple(batch), original)
        self.assertEqual(x_priority([good, good], book, NOW), 0)
        # A costly but complete quote may inform research. Its veto still applies.
        self.assertEqual(x_priority([over], book, NOW), 0)

    async def test_watch_mode_runs_the_chart_and_exit_checks_but_never_approves(self):
        book = {"equity": 10, "cash": 10, "reference_only": True, "positions": []}
        for closes, phrase in (((1.,), "Trigger not met"), (strong(NOW).closes, "Trigger met")):
            result, _, rejected = await self.evaluate(strong(NOW, closes=closes), book)
            self.assertFalse(result.approved)
            self.assertTrue({"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"} <= rejected)
            reasons = {v["agent"]:v["reason"] for v in result.votes}
            self.assertIn(phrase, reasons["SNIPER_EXEC"])
            self.assertIn("No executable wallet quote", reasons["SNIPER_EXEC"])
            self.assertIn("Full sale quote checked", reasons["EXIT_MANAGER"])
        broken = strong(NOW, exit_quote_at=NOW - 90)
        result, *_ = await self.evaluate(broken, book)
        reasons = {v["agent"]:v["reason"] for v in result.votes}
        self.assertIn("Exit quote expired", reasons["EXIT_MANAGER"])
        self.assertIn("Exit quote expired", reasons["SNIPER_EXEC"])

    async def evaluate(self, token, book=None, now=NOW):
        if book is None:
            book = {"equity": 10, "cash": 10, "positions": []}
        result, plan = await VotingEngine().evaluate(token, book, now)
        self.assertEqual(result.faults, ())
        self.assertEqual(tuple(b["agent"] for b in result.votes), AGENTS)
        rejected = {b["agent"] for b in result.votes if b["vote"] == "NO"}
        self.assertEqual(result.yes, 12 - len(rejected))
        return result, plan, rejected

    async def test_three_groups_of_four_distinct_voters(self):
        self.assertEqual(tuple(ROLE_NAMES[k] for k in AGENTS), EXPECTED)
        self.assertEqual(tuple(VOTERS), AGENTS)
        self.assertEqual(len(set(VOTERS.values())), 12)
        self.assertEqual((APPROVALS, VETOES), (10, {"RUG_GUARD", "MACRO_CHIEF"}))
        result, _, rejected = await self.evaluate(strong(NOW))
        self.assertEqual((result.yes, rejected, result.approved), (12, set(), True))

    async def test_creator_warning_never_looks_like_no_evidence(self):
        for status, detail in (("adverse observation on a prior mint","on a prior launch"),
                               ("recent adverse observation on this mint","on this launch"),
                               ("slow response · confirmed warning retained","other checks incomplete")):
            token = strong(NOW, dev_at=None, dev_dumps=1, dev_status=status)
            decision, plan, _ = await self.evaluate(token)
            row = describe(token, plan, NOW)
            self.assertFalse(row["dev_coverage"])
            self.assertIn("Adverse creator activity", row["dev_status"])
            self.assertIn(detail, row["dev_status"])
            self.assertIn("RUG_GUARD", decision.vetoes)

    async def test_links_members_and_legacy_totals_cannot_fill_missing_social_votes(self):
        token = strong(NOW, x_at=None, x_mentions=None, x_independent=None,
                       tg_at=None, tg_mentions=None, tg_independent=None, tg_forwarded=None,
                       tg_x_copies=None, tg_members=500_000, tg_link="https://t.me/example",
                       x_link="https://x.com/example", social_mentions=50_000)
        result, plan, rejected = await self.evaluate(token)
        self.assertEqual((rejected, result.yes, result.approved), (SOCIAL, 10, True))
        with patch.dict(os.environ, {"ENABLE_TELEGRAM_PUBLIC": "true",
                                     "ENABLE_WEIR": "true"}, clear=True):
            row = describe(token, plan, NOW)
        self.assertEqual(row["tg_members"], 500_000)
        self.assertFalse(row["x_coverage"] or row["tg_coverage"] or row["social_coverage"])
        self.assertIn("sizes only", row["tg_status"])
        self.assertIn("0/1", source_summary([row])["Social"])
        failed, _, no = await self.evaluate(replace(token, volume_windows=2))
        self.assertEqual((no, failed.yes, failed.approved), (SOCIAL | {"VOLUME_ANALYST"}, 9, False))

    async def test_public_sources_must_be_fresh_and_independent(self):
        for changes, expected in (
            ({"x_at": NOW - 121, "tg_at": NOW - 121}, SOCIAL),
            ({"x_at": NOW + 1, "tg_at": NOW + 1}, SOCIAL),
            ({"x_independent": 9, "tg_independent": 9}, SOCIAL),
            ({"x_bot_pct": 26, "tg_velocity_pct": 24}, SOCIAL),
            ({"tg_forwarded": None}, {"TG_SCANNER"}),
            ({"tg_x_copies": None}, {"TG_SCANNER"}),
        ):
            with self.subTest(changes=changes):
                _, _, rejected = await self.evaluate(strong(NOW, **changes))
                self.assertEqual(rejected, expected)

    async def test_wrong_migration_has_a_veto_even_with_ten_yes(self):
        for changes in ({"migration_verified": False}, {"migration_at": NOW - 91},
                        {"migration_pool": "other"}, {"migration_mint": "other"},
                        {"dex_id": "other"}, {"migration_source": ""}):
            with self.subTest(changes=changes):
                token = strong(NOW, **changes)
                result, plan, rejected = await self.evaluate(token)
                self.assertEqual(rejected, {"MIGRATION", "MACRO_CHIEF"})
                self.assertEqual((result.yes, result.vetoes, result.approved),
                                 (10, ("MACRO_CHIEF",), False))
                self.assertFalse(describe(token, plan, NOW)["migration_coverage"])

    async def test_fresh_developer_and_volume_evidence_do_not_share_one_clock(self):
        token = strong(NOW, dev_at=NOW - 121, volume_windows=2)
        _, plan, rejected = await self.evaluate(token)
        self.assertEqual(rejected, {"DEV_WATCHER", "VOLUME_ANALYST"})
        row = describe(token, plan, NOW)
        self.assertFalse(row["dev_coverage"] or row["volume_coverage"])
        self.assertTrue(row["migration_coverage"] and row["social_coverage"])
        result, _, no = await self.evaluate(strong(NOW, flow_at=NOW - 121))
        self.assertEqual(no, {"WHALE_TRACKER", "VOLUME_ANALYST", "RUG_GUARD"})
        self.assertEqual(result.vetoes, ("RUG_GUARD",))
        self.assertFalse(result.approved)

    async def test_adverse_creator_activity_survives_partial_history(self):
        for changes in ({"dev_rugs": 1, "dev_dumps": None},
                        {"dev_rugs": None, "dev_dumps": 1}):
            with self.subTest(changes=changes):
                token = strong(NOW, dev_at=None, dev_prior_launches=None, **changes)
                result, plan, rejected = await self.evaluate(token)
                self.assertEqual(rejected, {"DEV_WATCHER", "RUG_GUARD"})
                self.assertEqual((result.yes, result.vetoes, result.approved),
                                 (10, ("RUG_GUARD",), False))
                self.assertIn("Adverse", describe(token, plan, NOW)["dev_status"])

    async def test_no_attributable_sale_vetoes_eleven_yes(self):
        for count in (0, None, True):
            with self.subTest(count=count):
                result, _, no = await self.evaluate(strong(NOW, seller_wallets=count))
                self.assertEqual(no, {"RUG_GUARD"})
                self.assertEqual((result.yes, result.approved), (11, False))

    async def test_wrong_asset_size_quantity_or_clock_invalidates_both_legs(self):
        for changes in (
            {"quote_full": False}, {"quote_status": "unavailable"},
            {"quote_mint_in_scope": "other"}, {"quote_pool": "other"},
            {"entry_quote_raw": 999_999}, {"tokens_quote_raw": 0},
            {"return_quote_raw": None}, {"return_quote_raw": True},
            {"quote_at": NOW - 61, "exit_quote_at": NOW - 60},
            {"quote_at": NOW - 13}, {"exit_quote_at": NOW - 1},
            {"exit_quote_at": NOW + 1}, {"impact_pct": float("nan")},
        ):
            with self.subTest(changes=changes):
                token = strong(NOW, **changes)
                result, plan, rejected = await self.evaluate(token)
                self.assertEqual(rejected, {"LIQUIDITY_WARDEN", "SNIPER_EXEC",
                                            "EXIT_MANAGER", "MACRO_CHIEF"})
                self.assertEqual((result.vetoes, result.approved), (("MACRO_CHIEF",), False))
                self.assertFalse(describe(token, plan, NOW)["quote_coverage"])

    async def test_valid_but_expensive_quote_shows_coverage_and_rejects_entry(self):
        for changes in ({"return_quote_raw": 989_999}, {"impact_pct": 1.001}):
            with self.subTest(changes=changes):
                token = strong(NOW, **changes)
                result, plan, rejected = await self.evaluate(token)
                self.assertTrue({"SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"} <= rejected)
                self.assertTrue(describe(token, plan, NOW)["quote_coverage"])
                self.assertEqual((result.vetoes, result.approved), (("MACRO_CHIEF",), False))

    async def test_partial_sale_refresh_erases_previously_good_route_before_vote(self):
        # Use the public parser with a synthetic two-leg response and no network.
        book = {"positions": [], "cash": 8.4, "equity": 8.4, "sol_price": 60,
                "risk_mode": "balance_no_pause", "capital": 8.4, "capital_exact": "8.4",
                "budget": 10, "funded": True}
        token = strong(time.time(), source="live", mint=TOKEN, pair=POOL, quote_mint=WSOL,
                       liquidity_usd=30_000)
        plan = make_plan(token, book)
        self.assertEqual(plan.amount, .42)
        sales = []

        def respond(request):
            params = request.url.params
            data = _response(params, bridge=True)
            if params["inputMint"] == TOKEN:
                sales.append(int(params["amount"]))
                if len(sales) == 2:
                    data["routePlan"][0]["swapInfo"]["inAmount"] = str(MIN_TOKENS - 1)
            return httpx.Response(200, json=data, headers={"date": formatdate(usegmt=True)})

        self.enterContext(patch.object(entry_quotes, "_GAP", 0))
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as client:
            good = await entry_quotes.enrich_quotes(client, token, plan)
            self.assertTrue(good.quote_full, good.quote_status)
            result, _, _ = await self.evaluate(good, book, time.time())
            self.assertEqual((result.yes, result.approved), (12, True))
            partial = await entry_quotes.enrich_quotes(client, good, plan)
        self.assertEqual(sales, [MIN_TOKENS, MIN_TOKENS])
        self.assertFalse(partial.quote_full)
        self.assertIsNone(partial.entry_quote_raw)
        self.assertIsNone(partial.return_quote_raw)
        result, _, no = await self.evaluate(partial, book, time.time())
        self.assertFalse(SOCIAL & no)
        self.assertEqual((result.vetoes, result.approved), (("MACRO_CHIEF",), False))
