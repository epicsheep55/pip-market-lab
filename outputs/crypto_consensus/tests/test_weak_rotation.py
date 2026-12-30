"""One missed directional opportunity may take a stale repeat's place. No new vote."""
from dataclasses import replace
from unittest import TestCase
from tests.test_routing_memory import reviewed, decline
from tests.test_actionable_rank import pool, NOW, address
from data.feeds import rotate_weak_lead
from live.tokens import USDC

OVER="review limit reached at 999 signatures, earlier history unknown"
CURRENT=pool(31,buys_5m=100,sells_5m=7,volume_5m=9800,volume_median_5m=8000)
LEAD=pool(41)
A,B=pool(32),pool(33)
K=CURRENT.mint,CURRENT.pair
ITEMS=[CURRENT,A,B]


def record(at, **overrides):
    fields=dict(negative=('VOLUME_ANALYST',),dev=OVER,mint=CURRENT.mint,pair=CURRENT.pair,
                quote_mint=CURRENT.quote_mint,dex_id=CURRENT.dex_id,buys_5m=100,
                sells_5m=7,volume_5m=9000,volume_median_5m=8000,
                whale_wallets=0,whale_net_usd=0.,flow_wallets=15,flow_at=at,
                creator=address(739),quote="Quote deferred")
    return decline(at,**(fields|overrides))


def records():
    return reviewed(record(NOW-65,chart='Entry trigger met'),record(NOW-35))


def pick(*,ranked=ITEMS,others=(LEAD,),history=None,seen=None,retries=(),now=NOW):
    h=records() if history is None else history
    previous={CURRENT.mint:12} if seen is None else seen
    return rotate_weak_lead(ranked,[*ranked,*others],h,previous,retries,13,now)


class RotationTest(TestCase):
    def test_different_chart_label_does_not_hide_two_persistent_misses(self):
        self.assertTrue(records()[K].one_sided)
        result=pick()
        self.assertIs(result[0],LEAD)
        self.assertEqual(result[1:],[A,B])
        self.assertEqual(ITEMS,[CURRENT,A,B])
        self.assertIsNone(result[0].flow_at)
        self.assertIsNone(result[0].dev_at)

    def test_never_replace_on_a_single_or_replayed_read(self):
        first=record(NOW-65)
        for h in [reviewed(first),reviewed(first,record(NOW-35,flow_at=NOW-65)),
                  reviewed(first,record(NOW-35,observed_at=NOW-65)),reviewed(record(NOW-219),record(NOW-35))]:
            self.assertIs(pick(history=h),ITEMS)

    def test_distinct_identity_required(self):
        for changes in (dict(dex_id='pumpswap'),dict(creator=address(740)),dict(pair=address(9293)),
                        dict(mint=address(434)),dict(quote_mint=USDC)):
            now=[replace(CURRENT,**changes),A,B]
            self.assertIs(pick(ranked=now),now)
            self.assertIs(pick(history=reviewed(record(NOW-65,**changes),record(NOW-35))),ITEMS)

    def test_no_bad_or_improving_observation_may_establish_rejection(self):
        for changes in [dict(whale_wallets=1),dict(whale_wallets=None),dict(flow_wallets=0),
                        dict(whale_net_usd=None),dict(buys_5m=13,sells_5m=12),dict(buys_5m=0),
                        dict(volume_5m=22000),dict(dev='creator transactions verified 1/56'),
                        dict(dev='unknown'),dict(negative=()),dict(positive=('DEV_WATCHER',)),
                        dict(positive=('WHALE_TRACKER',)),dict(flow_at=NOW-400)]:
            with self.subTest(changes=changes):
                self.assertIs(pick(history=reviewed(record(NOW-65),record(NOW-35,**changes))),ITEMS)

    def test_new_trade_mix_or_measured_surge_immediately_reopens(self):
        for changes in [dict(buys_5m=13,sells_5m=12),dict(buys_5m=85,sells_5m=15),
                        dict(volume_5m=12000),dict(buys_5m=None),dict(observed_at=NOW-101)]:
            now=[replace(CURRENT,**changes),A,B]
            self.assertIs(pick(ranked=now),now)

    def test_reservation_recency_and_no_alternative(self):
        self.assertIs(pick(retries=(K,)),ITEMS)
        self.assertIs(pick(retries=((LEAD.mint,LEAD.pair),)),ITEMS)
        self.assertIs(pick(others=()),ITEMS)
        self.assertIs(pick(seen={CURRENT.mint:12,LEAD.mint:12}),ITEMS)
        self.assertIs(pick(seen={CURRENT.mint:9}),ITEMS)
        self.assertIs(pick(seen={}),ITEMS)
        self.assertIs(pick(now=NOW+56),ITEMS)
        self.assertIs(pick(others=(A,B)),ITEMS)
        for changes in (dict(change_5m=-.01),dict(liquidity_usd=24000),dict(buys_5m=10),
                        dict(migration_verified=False),dict(observed_at=NOW-180),dict(dex_id='other')):
            self.assertIs(pick(others=(replace(LEAD,**changes),)),ITEMS)
