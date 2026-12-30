"""The search queue is advisory. No ranking input is itself a YES."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from data import feeds
from data.review_memory import LastReview
from live.tokens import USDC
from tests.test_actionable_rank import NOW, pool


class FundedSearch(TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))
        self.thin = pool(1, volume_5m=45_000, age_minutes=25)
        self.deep = pool(2, liquidity_usd=100_000, volume_5m=12_000)
        self.direct = pool(3, quote_mint=USDC, volume_5m=6_000)
        self.markets = [self.thin, self.deep, self.direct]

    def pick(self, markets):
        return feeds._shortlist(markets, 1, 3, {}, funded_search=True)[0]

    def test_existing_activity_and_chart_tiers_come_first(self):
        self.assertIs(feeds._shortlist(self.markets, 1, 1, {})[0], self.thin)
        self.assertIs(self.pick(self.markets), self.direct)
        self.assertIs(self.pick(self.markets[:2]), self.deep)
        self.assertIs(self.pick([self.thin, replace(self.direct, volume_median_5m=5900)]), self.thin)
        self.assertIs(self.pick([self.deep, replace(self.direct, change_5m=-1)]), self.deep)
        self.assertIs(self.pick([self.deep, replace(self.direct, buys_5m=0)]), self.deep)
        self.assertIs(self.pick([self.deep, replace(self.direct, liquidity_usd=24_999)]), self.deep)
        self.assertIs(self.pick([self.thin, replace(self.deep, liquidity_usd=99_999)]), self.thin)
        self.assertTrue(all(not c.quote_full and c.migration_verified is None for c in self.markets))

    def test_rejected_leads_leave_room_for_stronger_mature_alternatives(self):
        bad = self.thin
        history = {(bad.mint, bad.pair): LastReview(
            NOW-30, "ownership or lock", bad.price, bad.volume_5m,
            bad.liquidity_usd, bad.dex_id, bad.quote_mint, True)}
        # Early activity can satisfy the old discovery heuristic despite a poor chart.
        young = [pool(i, age_minutes=19, change_5m=-5) for i in range(12, 15)]
        mature = [pool(i, volume_median_5m=1450) for i in range(52, 55)]
        full = [bad, *young, *mature]
        fresh, count = feeds._rotate(full, 3, history, (), NOW, {}, funded_search=True)
        self.assertEqual(count, 1)
        self.assertNotIn(bad, fresh)
        picked = feeds._shortlist(fresh, 3, 2, {}, funded_search=True)
        self.assertCountEqual(picked, mature)
        self.assertFalse(any(c.quote_full for c in picked))

    def test_preference_never_suppresses_the_reserved_issuer_or_rotation(self):
        other = [pool(i, volume_5m=5000) for i in range(11, 18)]
        due = ((self.thin.mint, self.thin.pair),)
        markets = [*self.markets, *other]
        covered, seen = set(), {}
        for tick in range(1, 20):
            found = feeds._shortlist(markets, 3, tick, seen, rechecks=due, funded_search=True)
            self.assertEqual(found[:2], [self.direct, self.thin])
            covered.update(c.mint for c in found)
        self.assertEqual(covered, {c.mint for c in markets})
