"""Offline, unsigned market fixtures exercise the actual tape and voting boundary."""
from dataclasses import replace
from decimal import Decimal
import json
from unittest import IsolatedAsyncioTestCase

from agents.common import Context
from agents.market import accumulation_signal, volume_analyst, volume_signal, whale_tracker
from core.models import Plan
from data.evidence import _tape
from tests.test_flow_evidence import CREATOR, MINT, NOW, POOL, QUOTE, TOKEN, event
from tests.test_shrine import address


def samples(fills):
    # Repeated wallet indices are separate transactions from the same signer.
    return [event(n, address(20 + signer), Decimal(str(signed)))
            for n, (signer, signed) in enumerate(fills, 1)]


def candidate(rows, watch=()):
    tape, _ = _tape(rows, MINT, CREATOR, set(watch), NOW, pool=POOL, quote=QUOTE)
    # Use the ordinary JSON types that travel between the scanner and voters.
    tape = json.loads(json.dumps(tape, allow_nan=False))
    return replace(TOKEN, buys_5m=13, sells_5m=12, volume_windows=3,
                   volume_median_5m=2_000, **tape)


def context(c):
    return Context(c, Plan(.50, .1), NOW, 10, 10, 0)


class NetFlowBoundary(IsolatedAsyncioTestCase):
    async def test_small_offsetting_sales_cannot_round_up_to_750(self):
        for sale, relation in (("-50.001", -1), ("-50.00000000000000001", -1),
                               ("-50", 0), ("-49.99999999999999999", 1), ("-49.999", 1)):
            with self.subTest(sale=sale):
                rows = samples([(1, 300), (1, sale), (2, 250), (3, 250), (4, 5), (5, -1)])
                c = candidate(rows)
                self.assertEqual(c.whale_wallets, 3)
                self.assertEqual((c.whale_net_usd > 750) - (c.whale_net_usd < 750), relation)
                self.assertEqual(accumulation_signal(c), relation >= 0)
                vote = await whale_tracker(context(c))
                self.assertEqual(vote["vote"], "NO" if relation < 0 else "YES")

    async def test_signed_split_fills_exactly_on_threshold_ignore_duplicates_and_order(self):
        rows = samples([(1, "300.20"), (1, "-50.01"), (1, "-0.02"), (1, "-0.17"),
                        (2, "250.00"), (3, "250.00"), (4, 4), (5, -4)])
        for order in (rows, [*reversed(rows), rows[0], rows[1]]):
            c = candidate(order)
            self.assertEqual(c.whale_net_usd, 750)
            self.assertEqual((await whale_tracker(context(c)))["vote"], "YES")

    async def test_net_includes_large_sellers_and_every_fill_of_a_tracked_signer(self):
        paired = [(1, "300.10"), (2, "300.20"), (3, "399.70"),
                  (4, "-250"), (5, "0.003"), (5, "-0.004")]
        rows = samples(paired)
        plain = candidate(rows)
        self.assertEqual(plain.whale_net_usd, 750)
        self.assertTrue(accumulation_signal(plain))
        tracked = candidate(rows, [address(25)])
        self.assertLess(tracked.whale_net_usd, 750)
        self.assertAlmostEqual(tracked.whale_net_usd, 749.999)
        self.assertEqual((await whale_tracker(context(tracked)))["vote"], "NO")

    async def test_a_subthreshold_trade_cannot_create_the_third_large_buyer(self):
        rows = samples([(1, 400), (2, 300), (3, "249.99999999999999999"), (4, 4), (5, -4)])
        c = candidate(rows)
        self.assertEqual(c.whale_wallets, 2)
        self.assertEqual((await whale_tracker(context(c)))["vote"], "NO")

    async def test_largest_buyer_at_half_is_allowed_but_any_excess_fails(self):
        for largest, passes in (("500", True), ("500.00000000000000001", False)):
            with self.subTest(largest=largest):
                c = candidate(samples([(1, largest), (2, 250), (3, 250), (4, 5), (5, -5)]))
                self.assertEqual(c.whale_dominance_pct <= 50, passes)
                self.assertEqual((await whale_tracker(context(c)))["vote"] == "YES", passes)


class ChurnBoundary(IsolatedAsyncioTestCase):
    async def test_exact_quarter_and_both_sides_of_the_limit(self):
        for sale, relation in (("-124.999", -1), ("-124.99999999999999999", -1),
                               ("-125", 0), ("-125.00000000000000001", 1), ("-125.001", 1)):
            with self.subTest(sale=sale):
                # $650 bought. The same signer sells $125 at the exact limit.
                # The remaining independent sellers contribute $225.
                fills = [(1, 150), (1, sale), *((s, 100) for s in range(2, 7)),
                         (7, -55), (8, -55), (9, -55), (10, -60)]
                c = candidate(samples(fills))
                self.assertEqual(c.flow_wallets, 10)
                self.assertEqual((c.wash_pct > 25) - (c.wash_pct < 25), relation)
                self.assertEqual(volume_signal(c), relation <= 0)
                vote = await volume_analyst(context(c))
                self.assertEqual(vote["vote"], "NO" if relation > 0 else "YES")

    async def test_split_decimal_churn_is_order_independent(self):
        fills = [(1, 150), (1, "-124.70"), (1, "-0.10"), (1, "-0.20"),
                 *((s, 100) for s in range(2, 7)), (7, -55), (8, -55), (9, -55), (10, -60)]
        rows = samples(fills)
        for order in (rows, [*reversed(rows), rows[1]]):
            c = candidate(order)
            self.assertEqual(c.wash_pct, 25)
            self.assertEqual(c.buy_share_pct, 65)
            self.assertEqual((await volume_analyst(context(c)))["vote"], "YES")

    async def test_dollar_share_stays_on_the_observed_side_of_each_limit(self):
        for total, passes in (("519.99999999999999999", False), ("520", True),
                              ("900", True), ("900.00000000000000001", False)):
            with self.subTest(total=total):
                total = Decimal(total)
                fills = [*((s, 100) for s in range(1, 6)), (6, total-500),
                         (7, -20), (8, -20), (9, -20), (10, total-940)]
                c = candidate(samples(fills))
                self.assertEqual(52 <= c.buy_share_pct <= 90, passes)
                self.assertEqual((await volume_analyst(context(c)))["vote"] == "YES", passes)

    def test_unbounded_precision_keeps_creator_warning_and_blocks_positive_flow(self):
        rows = samples([(1, 300), (2, 300), (3, 300), (4, 10), (5, -10)])
        rows += [event(6, CREATOR, -250),
                 event(7, address(21), -151, volume_in_usd="151." + "0"*520)]
        c = candidate(rows)
        self.assertEqual(c.dev_dumps, 1)
        self.assertIsNone(c.whale_net_usd)
        self.assertIsNone(c.wash_pct)
        self.assertIsNone(c.flow_at)
        self.assertFalse(accumulation_signal(c))
        self.assertFalse(volume_signal(c))
