"""Only discovery priorities can change, never a ballot or a slot count."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import httpx
from data import feeds, gecko_window
from live.tokens import USDC
from tests.test_actionable_rank import NOW, pool
from tests.test_migration import MINT, POOL
from tests import test_flow_rotation as fixture


class MarketPriority(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds.time, "time", return_value=NOW))
        self.large = pool(1, volume_5m=3000, buys_5m=64, sells_5m=56)
        self.tiny = pool(2, volume_5m=3100, buys_5m=78, sells_5m=59)

    def test_boundary_invalid_counts_and_both_sides(self):
        self.assertTrue(feeds._trade_room(self.large))
        for diff in (dict(volume_5m=2999.999), dict(volume_5m=float('nan')),
                     dict(buys_5m=True), dict(sells_5m=0), dict(buys_5m=None),
                     dict(sells_5m=6, buys_5m=13)):
            self.assertFalse(feeds._trade_room(replace(self.large, **diff)))

    def choose(self, items, funded=True, keys=(), n=3):
        return feeds._shortlist(items, n, 5, {}, funded_search=funded, rechecks=keys)

    def test_tiny_fills_only_change_ties_during_funded_scan(self):
        pair = [self.tiny, self.large]
        self.assertTrue(all(feeds._flow_tier(c,NOW) == 3 for c in pair))
        self.assertEqual(self.choose(pair, funded=False), pair)
        self.assertEqual(self.choose(pair), pair[::-1])
        self.assertEqual(self.choose(pair[:1]), pair[:1])
        direct = replace(self.tiny, quote_mint=USDC)
        self.assertEqual(self.choose([self.large,direct])[0], direct)
        cold = replace(self.large, volume_windows=2)
        self.assertEqual(self.choose([cold, self.tiny])[0], self.tiny)

    def test_follows_retry_order_and_keeps_third_slot(self):
        ordinary, x, origin = [pool(i) for i in (11,12,13)]
        choices = [self.large, self.tiny, ordinary,x,origin]
        for retry in ((ordinary,x,origin),(x,origin),(origin,)):
            keys = tuple((c.mint,c.pair) for c in retry)
            result = self.choose(choices, keys=keys)
            self.assertEqual(result[:2], [self.large, retry[0]])
            self.assertEqual(len({c.mint for c in result}), 3)


class TapePriority(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _:self.fail("network")))
        self.client = await self.enterAsyncContext(client)
        gecko_window.enable(client)
        self.window = gecko_window.budget(client)
        self.a = pool(4, volume_5m=8200)
        self.b = pool(5, mint=MINT, pair=POOL, dex_id="pumpswap",volume_5m=3600)
        self.c = pool(6, quote_mint=USDC,volume_5m=3500)
        self.warm = self.enterContext(patch.object(feeds, "has_recent_sample",return_value=True))

    def read(self, b=None, c=None, t=NOW, retry=()):
        return feeds._inspection_order([self.a,b or self.b,c or self.c],t,
                                       rechecks=retry,client=self.client)

    async def test_shift_only_after_throttle_and_with_backup(self):
        self.assertEqual(self.read(), [0,1,2])
        self.window.throttled()
        self.assertEqual(self.read(), [0,2,1])
        self.warm.assert_called_once_with(self.client, self.b)
        self.warm.return_value=False
        self.assertEqual(self.read(), [0,1,2])

    async def test_protect_age_migration_rank_and_rechecks(self):
        self.window.throttled()
        for x in (self.b,self.c):
            self.assertEqual(self.read(retry=((x.mint,x.pair),)), [0,1,2])
        self.assertEqual(self.read(t=NOW+90), [0,2,1])
        self.assertEqual(self.read(t=NOW+90.01), [0,1,2])
        for diff in (dict(mint=MINT), dict(pair=POOL), dict(volume_windows=1),
                     dict(migration_verified=False), dict(closes=(.028,.029,.03))):
            self.assertEqual(self.read(c=replace(self.c,**diff)), [0,1,2])
        self.assertEqual(self.read(b=replace(self.b,migration_verified=False)), [0,1,2])


class LaunchRecheck(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.FlowRotation.asyncSetUp

    async def test_scan_picks_origin_only_after_x_and_other_creator(self):
        coins = [pool(3,volume_5m=6200),pool(4,volume_5m=4400)] + [pool(i) for i in range(5,9)]
        self.items = {c.mint:c for c in coins}
        self.market._discover.return_value = (list(self.items), "fixture")
        self.enterContext(patch.object(feeds,"record_volume",
                                      return_value=dict(volume_windows=3,volume_median_5m=1000)))
        self.market.funded_search = True
        def key(c):
            return ((c.mint,c.pair),)
        origin,x,normal = coins[-3:]
        with (patch.object(feeds,"origin_rechecks",return_value=key(origin)) as check,
              patch("data.x_window.take_revisit",return_value=key(x)) as revisit,
              patch.object(feeds,"creator_rechecks",return_value=key(normal)) as prior):
            for preferred in (normal,x,origin):
                batch = await self.market.scan([],limit=3)
                self.assertEqual(len(batch.candidates),3)
                self.assertEqual(batch.candidates[1].mint,preferred.mint)
                if preferred is normal:
                    prior.return_value = ()
                else:
                    revisit.return_value = ()
            self.assertEqual(check.call_count,3)
            self.market.funded_search = False
            await self.market.scan([],limit=3)
            self.assertEqual(check.call_count,3)
