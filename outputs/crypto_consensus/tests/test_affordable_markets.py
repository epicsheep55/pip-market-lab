"""Funding only affects which market gets the next inspection. Never infer a vote."""
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from data import feeds
from data.review_memory import LastReview
from live.tokens import USDC
from tests.test_actionable_rank import NOW, pool
from tests.test_migration import MINT, POOL, USDC_POOL


def ready(i, **kw):
    return replace(pool(i, closes=(.028, .029, .03)), **kw)


def penalized(c):
    return LastReview(NOW-15, "ownership or lock", c.price, c.volume_5m,
                      c.liquidity_usd, c.dex_id, c.quote_mint, True)


class AffordableMarkets(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))
        self.mature = ready(13, mint=MINT, pair=POOL, dex_id="pumpswap", liquidity_usd=120_000,
                            price=.002, closes=(.00192,.00195,.002), volume_median_5m=1300)
        self.young = [ready(i, age_minutes=35, volume_5m=4100,
                            volume_median_5m=4000) for i in range(10,13)]
        self.bad = ready(1, age_minutes=35)
        self.record = {(self.bad.mint, self.bad.pair): penalized(self.bad)}

    def pick(self, candidates, **opt):
        return feeds._shortlist(candidates, 3, 20, opt.pop("seen",{}),
                                funded_search=True, sol_price=60., **opt)

    def rotate(self, more, **overrides):
        settings = dict(funded_search=True, sol_price=60.) | overrides
        return feeds._rotate([self.bad, *self.young, *more], 3, self.record, (), NOW, **settings)

    def test_unrelated_rejection_does_not_hide_one_lower_cost_market(self):
        self.assertTrue(feeds.fee_room(self.mature, 60))
        self.assertFalse(feeds._rank(self.mature)[1])
        self.assertFalse(feeds._flow_lead(self.mature, NOW))
        markets, count = self.rotate([self.mature])
        self.assertEqual(count, 1)
        self.assertCountEqual(markets, [*self.young, self.mature])
        picks = self.pick(markets)
        self.assertIn(self.mature, picks)
        self.assertEqual(len(picks), 3)
        self.assertTrue(all(not c.quote_full and c.impact_pct is None for c in picks))
        self.assertNotIn(self.mature, self.rotate([self.mature], funded_search=False)[0])

    def test_keep_at_most_one_alternative_and_never_promote_a_penalty_or_failed_market(self):
        direct = replace(self.mature, pair=USDC_POOL, quote_mint=USDC)
        # The extra reserved lead must have a path to a migration check.
        other = ready(17, quote_mint=USDC, volume_median_5m=1400)
        self.assertCountEqual(self.rotate([other])[0], self.young)
        self.assertCountEqual(self.rotate([self.mature, direct])[0], [*self.young, direct])
        for changes in (dict(pair="invalid"), dict(closes=()), dict(change_5m=-1),
                        dict(observed_at=NOW-600), dict(volume_5m=990), dict(buys_5m=7),
                        dict(migration_verified=False), dict(price=.0012), dict(liquidity_usd=99999)):
            self.assertCountEqual(self.rotate([replace(self.mature, **changes)])[0],self.young)
        self.record[self.mature.mint,self.mature.pair] = penalized(self.mature)
        self.assertCountEqual(self.rotate([self.mature])[0], self.young)

    def test_never_add_a_quiet_market_over_a_full_round_of_surge_leads(self):
        self.young = [replace(c, volume_median_5m=1800) for c in self.young]
        self.assertTrue(all(feeds._flow_lead(c, NOW) for c in self.young))
        self.assertCountEqual(self.rotate([self.mature])[0], self.young)

    def test_second_surge_prioritizes_a_cheaper_pool_even_below_3000_dollars(self):
        leader = ready(50, quote_mint=USDC, volume_5m=35000)
        low = replace(self.mature, volume_5m=2999)
        thin = ready(21, volume_5m=8800)
        deep = ready(23, liquidity_usd=180000, volume_5m=9100)
        watch = ready(24, quote_mint=USDC, volume_5m=3400)
        seen = {low.mint:17, deep.mint:16}
        group = [thin, leader, low, deep]
        self.assertEqual(self.pick(group,seen=seen.copy())[:2],[leader,low])
        self.assertEqual(self.pick([*group,watch],seen=seen.copy())[:2],[leader,watch])
        self.assertEqual(self.pick([thin,leader,deep],seen=seen.copy())[:2],[leader,deep])
        self.assertEqual(self.pick(group,rechecks=((thin.mint,thin.pair),))[:2],[leader,thin])
        self.assertEqual(self.pick(group,seen={low.mint:19})[:2],[leader,deep])

    def test_prioritization_preserves_a_slot_for_unrestricted_exploration(self):
        leader = ready(50, quote_mint=USDC, volume_5m=35000)
        surge = replace(self.mature, volume_5m=2400)
        options = [ready(i, volume_5m=2000, volume_median_5m=1800, age_minutes=2100)
                   for i in range(101,106)]
        universe = [leader, surge, *options]
        seen, visited = {}, set()
        for tick in range(20):
            result = feeds._shortlist(universe,3,tick,seen,funded_search=True,sol_price=60.)
            self.assertEqual(len({c.mint for c in result}), 3)
            self.assertIs(result[0],leader)
            visited.update(c.mint for c in result)
        self.assertEqual(visited, {c.mint for c in universe})
