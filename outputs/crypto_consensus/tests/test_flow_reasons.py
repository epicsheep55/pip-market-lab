"""Vote wording distinguishes measured failures from incomplete flow evidence."""
from __future__ import annotations

from dataclasses import replace
from unittest import IsolatedAsyncioTestCase

from agents.common import Context
from agents.market import volume_analyst, whale_tracker
from core.models import MAX_AGE, Plan
from core.voting_engine import valid
from data.mock import strong

NOW = 1_800_000_000


class FlowReasons(IsolatedAsyncioTestCase):
    async def check(self, voter, decision, confidence, **changes):
        token = replace(strong(NOW), **changes)
        ballot = await voter(Context(token, Plan(.42, .1), NOW, 8, 8, 0))
        agent = "WHALE_TRACKER" if voter is whale_tracker else "VOLUME_ANALYST"
        self.assertTrue(valid(ballot, agent))
        self.assertEqual((ballot["vote"], ballot["confidence"]), (decision, confidence))
        return ballot["reason"]

    async def test_large_buys_can_dominate_value_and_still_fail_the_trade_count(self):
        review = dict(buys_5m=10, sells_5m=25, buy_share_pct=87.13)
        await self.check(whale_tracker, "YES", 68, **review)
        reason = await self.check(volume_analyst, "NO", 70, **review)
        self.assertTrue(reason.startswith("5m DEX buys 10/35, 28.57% (need 52–85%)"))
        self.assertIn("Sample buys 87.13% USD (52–90%)", reason)
        self.assertEqual(reason.count("need"), 1)

    async def test_all_measured_failures_precede_passing_checks(self):
        reason = await self.check(volume_analyst, "NO", 70, buy_share_pct=96,
                                  volume_5m=8000, flow_wallets=9, wash_pct=30)
        self.assertTrue(reason.startswith("Sample buys 96% USD (need 52–90%)"))
        for miss in ("Volume 1x median (need 1.5x+)", "9 wallets (need 10+)", "Churn 30% (need ≤25%)"):
            self.assertLess(reason.index(miss), reason.index("5m DEX buys"))
        self.assertEqual(reason.count("need"), 4)

    async def test_threshold_endpoints_pass_for_both_agents(self):
        for buys, share in ((52, 52), (85, 90)):
            review = dict(buys_5m=buys, sells_5m=100 - buys, buy_share_pct=share,
                          whale_wallets=3, whale_net_usd=750, whale_dominance_pct=50,
                          volume_5m=12000, flow_wallets=10, wash_pct=25)
            for voter, confidence in ((volume_analyst, 70), (whale_tracker, 68)):
                with self.subTest(buys=buys, voter=voter):
                    reason = await self.check(voter, "YES", confidence, **review)
                    self.assertNotIn("need", reason)

    async def test_exact_decimal_turnover_boundary_matches_search(self):
        from data.review_memory import measured_surge
        for amount, passed in [(2457.6, True), (2457.5999999999995, False)]:
            review = dict(volume_5m=amount, volume_median_5m=1638.4)
            self.assertIs(measured_surge(replace(strong(NOW), **review)), passed)
            reason = await self.check(volume_analyst, "YES" if passed else "NO", 70, **review)
            self.assertIn("Volume 1.5x" if passed else "Volume <1.5x", reason)

    async def test_four_window_decimal_median_and_large_ratio(self):
        from data.volume_windows import VolumeWindows
        windows = VolumeWindows()
        for i, amount in enumerate([800, 819.2, 1638.4, 2000, 1843.2]):
            at = NOW - (4-i)*300
            c = replace(strong(at), source="live", observed_at=at, pair="same", age_minutes=90, volume_5m=amount)
            observed = windows.observe(c, at)
        self.assertEqual(observed["volume_median_5m"], 1228.8)
        await self.check(volume_analyst, "YES", 70, volume_5m=1843.2, **observed)
        await self.check(volume_analyst, "YES", 70, volume_5m=1e16, volume_median_5m=1e-12)
        windows = VolumeWindows()
        for i, amount in enumerate([900, 1000, 1000.0000000000001, 1100, 1500]):
            at = NOW - (4-i)*300
            observed = windows.observe(replace(c, observed_at=at, volume_5m=amount), at)
        await self.check(volume_analyst, "NO", 70, volume_5m=1500, **observed)

    async def test_zero_trades_and_sparse_dex_sample_stay_negative(self):
        empty = await self.check(volume_analyst, "NO", 70, buys_5m=0, sells_5m=0)
        self.assertTrue(empty.startswith("0 DEX trades (need 20+)"))
        self.assertIn("DEX buy share unknown", empty)
        self.assertNotIn("0/0", empty)
        few = await self.check(volume_analyst, "NO", 70, buys_5m=7, sells_5m=3)
        self.assertTrue(few.startswith("10 DEX trades (need 20+)"))
        self.assertEqual(few.count("need"), 1)

    async def test_net_or_concentration_can_each_block_smart_money(self):
        for changes, start in (
            (dict(whale_wallets=2), "Large/tracked buyers 2 (need 3+)"),
            (dict(whale_net_usd=-300.13), "Net USD -300.13 (need $750+)"),
            (dict(whale_dominance_pct=57), "Largest share 57% (need ≤50%)"),
            (dict(whale_dominance_pct=0), "Largest share 0% (need above 0%)"),
        ):
            with self.subTest(changes=changes):
                reason = await self.check(whale_tracker, "NO", 68, **changes)
                self.assertTrue(reason.startswith(start))
                self.assertEqual(reason.count("need"), 1)

    async def test_rounding_never_hides_a_threshold_miss(self):
        for voter, confidence, changes, phrase in (
            (whale_tracker, 68, dict(whale_net_usd=749.9999), "Net USD <750"),
            (whale_tracker, 68, dict(whale_dominance_pct=50.0001), "Largest share >50%"),
            (volume_analyst, 70, dict(volume_5m=11999.99), "Volume <1.5x"),
            (volume_analyst, 70, dict(buy_share_pct=51.99999), "Sample buys <52%"),
            (volume_analyst, 70, dict(wash_pct=25.00001), "Churn >25%"),
            (volume_analyst, 70, dict(buys_5m=85001, sells_5m=14999), "85001/100000, >85%"),
        ):
            with self.subTest(changes=changes):
                reason = await self.check(voter, "NO", confidence, **changes)
                self.assertIn(phrase, reason.split(" · ")[0])

    async def test_unverifiable_measurements_are_identified_and_never_invented(self):
        for voter, changes, label in (
            (volume_analyst, dict(buys_5m=None), "DEX buy and sell counts"),
            (volume_analyst, dict(buy_share_pct=None), "USD buy share"),
            (volume_analyst, dict(observed_at=NOW - MAX_AGE - 1), "fresh DEX volume"),
            (volume_analyst, dict(wash_pct=float("nan")), "churn"),
            (whale_tracker, dict(whale_wallets=None), "large buyer count"),
            (whale_tracker, dict(whale_net_usd=None), "net USD flow"),
            (whale_tracker, dict(whale_dominance_pct=None), "largest buyer share"),
            (whale_tracker, dict(flow_wallets=2), "consistent wallet count"),
            (whale_tracker, dict(flow_at=NOW - MAX_AGE - 1), "fresh wallet sample"),
        ):
            with self.subTest(changes=changes):
                reason = await self.check(voter, "NO", 0, **changes)
                self.assertIn(label, reason)
                self.assertNotIn("nan", reason)
                self.assertNotIn("None", reason)
