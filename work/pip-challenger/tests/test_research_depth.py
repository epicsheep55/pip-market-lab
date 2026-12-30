"""Offline tests for the pool stability feature. Run from the staged scanner."""
from dataclasses import replace
from decimal import Decimal
import unittest

from core.models import Candidate
from live.tokens import WSOL, USDC
from tests.test_migration import MINT, POOL, USDC_POOL

from research.pool_stability import PoolStability, MAX_ROWS, MAX_POINTS


T = 1_800_000_000


def sample(offset, usd=100_000, **kwargs):
    # Synthetic token and prices with a public, canonical PDA fixture.
    c = Candidate(MINT, "TEST", (usd / 100_000) ** 2, T + offset,
                  source="live", pair=POOL, dex_id="pumpswap", quote_mint=WSOL,
                  liquidity_usd=usd)
    return replace(c, **kwargs)


class DepthHistory(unittest.TestCase):
    def setUp(self):
        self.s = PoolStability()

    def submit(self, c, lag=0):
        t = c.observed_at+lag
        self.s.update([c], t)
        return self.s.read(c, t)

    def trace(self, values=(100_000,99_000,96_000,97_000,99_500), times=(0,30,60,90,120)):
        for v,t in zip(values,times, strict=True):
            last = self.submit(sample(t,v))
        return last

    def test_spot_decline_with_unchanged_proxy(self):
        r = self.trace()
        self.assertTrue(r.ready and r.passed and r.stable and r.recovered)
        self.assertEqual(r.raw_drawdown_pct,4)
        self.assertAlmostEqual(r.adjusted_drawdown_pct,0,places=10)
        self.assertEqual((r.samples,r.seconds),(5,120))

    def test_fixed_price_depth_loss_survives_full_recovery(self):
        for ix,d in enumerate((100000,98000,96000,98000,100000)):
            r=self.submit(sample(ix*30,d,price=1.0))
        self.assertTrue(r.ready and r.recovered)
        self.assertEqual(r.adjusted_drawdown_pct,4)
        self.assertFalse(r.passed or r.stable)

    def test_rising_price_can_mask_a_withdrawal(self):
        for ix,d in enumerate((100000,99000,98000,99500,101000)):
            r=self.submit(sample(ix*30,d,price=1+ix*0.05))
        self.assertTrue(r.ready and r.recovered)
        self.assertLess(r.adjusted_change_pct,-5)
        self.assertFalse(r.passed)

    def test_final_stability_threshold(self):
        for end, good in [(99000,True),(98999.999,False)]:
            with self.subTest(end=end):
                self.s.clear()
                for ix,d in enumerate((100000,99000,98000,99000,end)):
                    r=self.submit(sample(ix*30,d,price=1.))
                self.assertTrue(r.ready)
                self.assertEqual(r.stable,good)

    def test_half_recovery_boundary(self):
        self.assertTrue(self.trace((100000,99000,96000,97000,98000)).passed)
        self.s.clear()
        self.assertFalse(self.trace((100000,99000,96000,97000,97999.999)).passed)

    def test_raw_depth_limit(self):
        self.assertTrue(self.trace((100000,99000,92000,97000,98000)).passed)
        self.s.clear()
        self.assertFalse(self.trace((100000,99000,91999.999,97000,98000)).passed)

    def test_steady_increase_is_not_a_rebound(self):
        r=self.trace((100000,100100,100200,100300,100400))
        self.assertTrue(r.ready and r.stable)
        self.assertFalse(r.passed or r.recovered)

    def test_no_fresh_snapshot_no_read(self):
        self.trace()
        c=sample(120,99500)
        self.assertTrue(self.s.read(c,T+195).passed)
        self.assertFalse(self.s.read(c,T+195.001).ready)
        self.assertFalse(self.s.read(c,T+119.99).ready)
        self.s.update([],T+150)
        self.assertFalse(self.s.read(c,T+150).ready)

    def test_short_duplicate_and_constant_history_is_insufficient(self):
        self.assertFalse(self.trace(times=(0,10,20,30,40)).ready)
        self.s.clear()
        for _ in range(15):
            self.assertFalse(self.submit(sample(0)).ready)
        self.s.clear()
        self.assertFalse(self.trace((100000,)*5).ready)
        self.s.clear()
        self.assertFalse(self.trace((100000,99000,100000,99000,100000)).ready)

    def test_spacing_and_span(self):
        self.assertTrue(self.trace(times=(0,20,40,60,120)).ready)
        self.s.clear()
        self.assertFalse(self.trace(times=(0,20,40,60,119.999)).ready)
        self.s.clear()
        self.assertTrue(self.trace(times=(0,20,40,75,150)).ready)
        self.s.clear()
        self.assertFalse(self.trace(times=(0,20,40,75,150.01)).ready)

    def test_processing_lag_uses_real_observation_gap(self):
        self.trace()
        self.assertTrue(self.submit(sample(195,99000),lag=30).ready)

    def test_rapid_extra_drop_is_never_hidden(self):
        self.trace()
        self.submit(sample(122,81000))
        r=self.submit(sample(150,99500))
        self.assertTrue(r.ready)
        self.assertFalse(r.passed)
        self.assertEqual(r.raw_drawdown_pct,19)

    def test_market_identity_and_malformed_data_reset(self):
        for change in [dict(pair=USDC_POOL,quote_mint=USDC),dict(pair=USDC_POOL),
                       dict(quote_mint=USDC),dict(dex_id="raydium"),dict(source="mock"),
                       dict(price=float("nan")),dict(liquidity_usd=True),
                       dict(price=None),dict(liquidity_usd=-1),dict(price=Decimal("1"))]:
            with self.subTest(change=change):
                self.s.clear()
                self.trace()
                self.assertFalse(self.submit(sample(150,100000,**change)).ready)
                self.assertFalse(self.submit(sample(180,99000)).ready)

    def test_current_market_binding(self):
        self.trace()
        c=sample(120,99500)
        for change in (dict(price=1.),dict(liquidity_usd=1),dict(source="mock"),
                       dict(observed_at=T+119), dict(pair=USDC_POOL,quote_mint=USDC)):
            self.assertFalse(self.s.read(replace(c,**change), T+120).ready)
        self.assertTrue(self.s.read(c,T+120).ready)

    def test_different_data_same_timestamp_clears(self):
        self.trace()
        self.assertFalse(self.submit(sample(120,99100)).ready)
        self.assertFalse(self.submit(sample(150)).ready)

    def test_duplicate_observations_and_batch_conflict(self):
        self.trace()
        good=sample(150,99500)
        self.s.update([good,good],T+150)
        self.assertEqual(self.s.read(good,T+150).samples,6)
        self.s.update([good,sample(150,99501)],T+150)
        self.assertFalse(self.s.read(good,T+150).ready)
        self.assertFalse(self.submit(sample(180)).ready)

    def test_backwards_or_future_clock(self):
        self.trace()
        self.s.update([sample(119)],T+150)
        self.assertFalse(self.submit(sample(180)).ready)
        self.s.clear()
        self.trace()
        self.s.update([sample(150)],T+149)
        self.assertFalse(self.submit(sample(180)).ready)
        self.s.clear()
        self.trace()
        self.s.update([],T+119)
        self.assertFalse(self.submit(sample(180)).ready)

    def test_capacity_is_bounded(self):
        self.trace()
        self.s.update([sample(150)]*(MAX_ROWS+1),T+150)
        self.assertFalse(self.submit(sample(180)).ready)
        self.s.clear()
        for ix in range(MAX_POINTS+1):
            r=self.submit(sample(ix*5,100000+ix))
        self.assertFalse(r.ready)

    def test_supports_canonical_usdc(self):
        for ix,d in enumerate((100000,99000,96000,98000,99000)):
            r=self.submit(sample(ix*30,d,pair=USDC_POOL,quote_mint=USDC))
        self.assertTrue(r.ready and r.passed)

    def test_expired_drawdown_leaves_window(self):
        self.trace((100000,96000,90000,95000,99000))
        for ix,d in enumerate((100000,99000,96000,98000,99000,100000,100000,100000,100000,100000)):
            r=self.submit(sample(150+ix*30,d))
        self.assertTrue(r.ready and r.passed)
        self.assertLessEqual(r.seconds,300)
        self.assertLessEqual(r.raw_drawdown_pct,4)


class ShadowVote(unittest.IsolatedAsyncioTestCase):
    async def test_missing_evidence_cannot_approve(self):
        s = PoolStability()
        c = sample(0)
        result = await s.shadow_vote(c, T)
        self.assertEqual(result["vote"], "NO")
        self.assertEqual(result["confidence"], 0)

    async def test_experimental_name_does_not_impersonate_social_voters(self):
        s = PoolStability()
        for ix,d in enumerate((100000,99000,96000,98000,99000)):
            c = sample(ix*30, d)
            s.update([c], c.observed_at)
        result = await s.shadow_vote(c, c.observed_at)
        self.assertEqual(set(result), {"agent","vote","confidence","reason"})
        self.assertEqual((result["agent"], result["vote"]), ("POOL_STABILITY","YES"))


if __name__ == "__main__":
    unittest.main()
