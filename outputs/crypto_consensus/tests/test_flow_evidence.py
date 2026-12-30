"""Pool-specific trade evidence and rolling volume baselines, entirely offline."""
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from agents.common import Context
from agents.market import whale_tracker
from agents.proof import recent_sale
from core.models import MAX_AGE, Candidate, Plan
from core.voting_engine import VotingEngine
from data import evidence, feeds
from data.mock import strong
from data.volume_windows import VolumeWindows

NOW = 1_800_000_000
MINT, POOL, QUOTE, CREATOR, A, B, C, D, E, F = (
    str(Pubkey.from_bytes(bytes([i]) * 32)) for i in range(1, 11)
)
TOKEN = Candidate(MINT, "POOL", 1, NOW, pair=POOL, quote_mint=QUOTE, creator=CREATOR,
                  age_minutes=120, volume_5m=3000)


def event(number, wallet, usd, age=5, **attrs):
    buy = usd > 0
    return {"type": "trade", "id": str(number), "attributes": {
        "tx_hash": str(Signature.from_bytes(bytes([number]) * 64)),
        "tx_from_address": wallet,
        "block_timestamp": datetime.fromtimestamp(NOW - age, UTC).isoformat(),
        "kind": "buy" if buy else "sell",
        "from_token_address": QUOTE if buy else MINT,
        "to_token_address": MINT if buy else QUOTE,
        "from_token_amount": str(abs(usd)),
        "to_token_amount": str(abs(usd)),
        "volume_in_usd": str(abs(usd)),
        "is_anomalous": False,
        **attrs,
    }}


def sample():
    return [event(1, A, 500, 65), event(2, A, -200, 37),
            event(3, B, 250, 40), event(4, C, 250, 12),
            event(5, D, -100, 3), event(6, D, -10, 2)]


class PoolFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.rows = sample()
        self.status = 200
        self.calls = []
        self.enterContext(patch.object(evidence, "_read_observations", return_value={}))
        self.enterContext(patch.object(evidence, "time",
                                      SimpleNamespace(time=lambda: NOW, monotonic=lambda: 0)))

        async def skip_creator(client, candidate, *args, **kwargs):
            return candidate

        self.enterContext(patch.object(evidence, "observe_launch", skip_creator))

        def reply(request):
            self.assertEqual(request.url.path, f"/api/v2/networks/solana/pools/{POOL}/trades")
            self.calls.append(request.url.path)
            return httpx.Response(self.status, json={"data": self.rows})

        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(reply)))

    async def scan(self, token=TOKEN, pool=None):
        return await evidence.enrich(self.client, token, None, pool)

    async def test_net_dominance_distinct_wallets_repeated_trades_and_block_time(self):
        self.rows += [self.rows[0], event(7, E, -300, 20)]
        c = await self.scan()
        self.assertEqual((c.whale_net_usd, c.whale_wallets), (500, 3))
        self.assertEqual(c.whale_dominance_pct, 37.5)  # 300 / (300 + 250 + 250)
        self.assertEqual((c.flow_wallets, c.seller_wallets, c.flow_at), (5, 3, NOW - 2))
        self.assertEqual(c.sale_at, NOW - 2)
        self.assertTrue(any("2 repeat swaps" in note for note in c.notes))
        self.assertAlmostEqual(c.wash_pct, 100 * 400 / 1610)

    async def test_repeated_signer_and_absence_of_large_buyers(self):
        self.rows = [event(i, A, 100) for i in range(1, 10)]
        c = await self.scan()
        self.assertEqual((c.flow_wallets, c.seller_wallets, c.whale_wallets), (1, 0, 0))
        self.assertIsNone(c.whale_dominance_pct)
        self.assertIsNone(c.sale_at)
        with patch.object(evidence, "_read_observations", return_value={"smart_wallets": [A]}):
            c = await self.scan()
        self.assertEqual((c.whale_wallets, c.whale_dominance_pct), (1, 100))

    async def test_measured_zero_large_buyers_is_distinct_from_missing_flow(self):
        for amount in (100, -400):
            self.rows = [event(i, A, amount) for i in range(1, 6)]
            c = await self.scan()
            ctx = Context(c, Plan(.50, .1), NOW, 10, 10, 0)
            measured = await whale_tracker(ctx)
            self.assertEqual(measured["vote"], "NO")
            self.assertGreater(measured["confidence"], 0)
            self.assertIn("No large or tracked wallet increased its holdings", measured["reason"])
            for change in ({"flow_at": None}, {"flow_at": NOW - MAX_AGE - 1},
                           {"whale_wallets": None}, {"whale_net_usd": None},
                           {"whale_net_usd": 500}, {"flow_wallets": 0},
                           {"whale_dominance_pct": 30}):
                with self.subTest(change=change):
                    missing = await whale_tracker(replace(ctx, token=replace(c, **change)))
                    self.assertEqual((missing["vote"], missing["confidence"]), ("NO", 0))
                    self.assertNotEqual(missing["reason"], measured["reason"])

    async def test_buy_cannot_refresh_a_sale_during_voting_or_recheck(self):
        self.rows = [event(i, A, 100, 0) for i in range(1, 6)]
        self.rows.append(event(6, B, -20, MAX_AGE - 1))
        c = await self.scan()
        self.assertEqual((c.seller_wallets, c.sale_at, c.flow_at), (1, NOW - MAX_AGE + 1, NOW))
        self.assertTrue(recent_sale(c, NOW + 1))
        self.assertFalse(recent_sale(c, NOW + 1.01))
        token = strong(NOW, flow_at=c.flow_at, seller_wallets=c.seller_wallets, sale_at=c.sale_at)
        engine = VotingEngine()
        book = {"equity": 10, "cash": 10, "positions": []}
        initial, _ = await engine.evaluate(token, book, NOW)
        repeated, _ = await engine.evaluate(token, book, NOW + 15)
        self.assertTrue(initial.approved)
        self.assertEqual((repeated.yes, repeated.approved, repeated.vetoes, repeated.faults),
                         (11, False, ("RUG_GUARD",), ()))

    async def test_only_the_latest_qualifying_standalone_sale_counts(self):
        roundtrip = event(10, E, -12, 1)
        self.rows = [event(i, A, 100, 2) for i in range(1, 6)]
        self.rows += [event(6, C, -8, 57), event(7, B, -9, 35), event(8, B, -10, 73),
                      event(9, CREATOR, -25, 0), roundtrip,
                      event(11, E, 12, 1, tx_hash=roundtrip["attributes"]["tx_hash"]),
                      event(12, D, -99, 3, pool_address=F), event(13, D, -7, 4, failed=True)]
        for _ in range(2):
            c = await self.scan()
            self.assertEqual((c.seller_wallets, c.sale_at, c.flow_at), (2, NOW - 35, NOW))
            self.rows.reverse()
        unknown = await self.scan(replace(c, creator=""))
        self.assertEqual((unknown.seller_wallets, unknown.sale_at), (0, None))
        self.assertFalse(recent_sale(unknown, NOW))

    async def test_missing_invalid_and_inconsistent_sale_fields_fail_closed(self):
        c = await self.scan()
        self.assertTrue(recent_sale(c, NOW))
        for change in ({"sale_at": None}, {"sale_at": True}, {"sale_at": float("nan")},
                       {"sale_at": NOW + 1}, {"sale_at": NOW - 1}, {"flow_at": None},
                       {"flow_at": NOW - MAX_AGE - 1}, {"flow_at": NOW + 1},
                       {"seller_wallets": None}, {"seller_wallets": True}, {"seller_wallets": 0},
                       {"pair": ""}, {"creator": ""}):
            with self.subTest(change=change):
                self.assertFalse(recent_sale(replace(c, **change), NOW))

    async def test_sellers_must_have_distinct_recent_standalone_sales(self):
        self.rows = [event(i, A, 500) for i in range(1, 6)]
        self.rows += [
            event(10, B, -7), event(11, B, -10),
            event(12, C, -25, MAX_AGE + 1), event(13, CREATOR, -250),
            event(14, D, -50, to_token_amount="0"),
            event(15, D, -50, from_token_amount=None),
            event(16, D, -50, tx_hash="invalid"),
            event(17, E, -50, failed=True), event(18, E, -50, status="failed"),
            event(19, E, -50, kind="buy"), event(20, E, -50, is_anomalous=True),
            event(21, F, -50), event(22, F, 50, tx_hash=event(21, F, -50)["attributes"]["tx_hash"]),
        ]
        c = await self.scan()
        self.assertEqual(c.seller_wallets, 1)
        self.assertEqual(c.dev_dumps, 1)  # adverse creator sale retained

    async def test_conflicting_ids_and_transactions_never_add_signers(self):
        tx = event(10, E, -500)["attributes"]["tx_hash"]
        self.rows += [event(10, E, -500), event(11, F, -500, tx_hash=tx),
                      event(12, E, -500), event(12, F, -500)]
        c = await self.scan()
        self.assertEqual((c.flow_wallets, c.seller_wallets), (4, 2))

    async def test_different_mint_pool_and_quote_are_excluded(self):
        self.rows += [event(10, E, -500, pool_address=F),
                      event(11, E, -500, from_token_address=F),
                      event(12, E, -500, to_token_address=F)]
        c = await self.scan()
        self.assertEqual((c.flow_wallets, c.seller_wallets), (4, 2))
        mismatch = await self.scan(c, F)
        self.assertIsNone(mismatch.flow_at)
        self.assertIsNone(mismatch.seller_wallets)
        self.assertIsNone(mismatch.sale_at)
        self.assertEqual(len(self.calls), 1)

    async def test_incomplete_trades_and_a_single_multifill_transaction_cannot_qualify(self):
        self.rows = sample()[:4] + [
            event(10, E, 5000, tx_hash="missing"),
            event(11, E, 5000, from_token_amount=None),
            event(12, E, 5000, to_token_amount="NaN"),
            event(13, "1" * 32, 5000),
        ]
        self.assertIsNone((await self.scan()).flow_wallets)
        tx = self.rows[0]["attributes"]["tx_hash"]
        self.rows = [event(i, A, 500, tx_hash=tx) for i in range(1, 7)]
        self.assertIsNone((await self.scan()).flow_at)

    async def test_stale_or_unidentified_pair_cannot_get_positive_flow_fields(self):
        for token in (replace(TOKEN, quote_mint=""), replace(TOKEN, observed_at = NOW + 1),
                      replace(TOKEN, observed_at = NOW - MAX_AGE - 1)):
            c = await self.scan(token)
            self.assertIsNone(c.flow_wallets)
            self.assertIsNone(c.flow_at)
            self.assertIsNone(c.seller_wallets)
            self.assertIsNone(c.sale_at)
            self.assertIsNone(c.whale_dominance_pct)

    async def test_sparse_stale_future_and_outage_cannot_recycle_old_signals(self):
        prior = await self.scan()
        for rows, status in ((sample()[:4], 200),
                             ([event(i, B, 500, MAX_AGE + 1) for i in range(1, 10)], 200),
                             ([event(i, B, 500, -1) for i in range(1, 10)], 200),
                             (sample(), 503)):
            self.rows, self.status = rows, status
            c = await self.scan(prior)
            for field in ("flow_at", "flow_wallets", "seller_wallets", "sale_at", "whale_dominance_pct",
                          "whale_net_usd", "wash_pct", "buy_share_pct"):
                self.assertIsNone(getattr(c, field), field)

    async def test_creator_timeout_clears_previous_verification_keeps_tape(self):
        async def timeout(*args, **kwargs):
            raise TimeoutError

        with patch.object(evidence, "observe_launch", timeout):
            c = await self.scan(replace(TOKEN, dev_at=NOW))
        self.assertIsNone(c.dev_at)
        self.assertEqual(c.dev_status, "Creator check timed out before verification")
        self.assertEqual(c.seller_wallets, 2)

    async def test_unreviewed_quotes_warm_baseline_without_extra_requests(self):
        for seconds, total in ((900, 1200), (600, 1500), (300, 8000), (0, 3000)):
            quote = replace(TOKEN, observed_at = NOW - seconds, volume_5m=total)
            evidence.record_volume(self.client, quote, quote.observed_at)
        c = await self.scan()
        self.assertEqual((c.volume_windows, c.volume_median_5m), (3, 1500))
        self.assertEqual(len(self.calls), 1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as fresh:
            other = await evidence.enrich(fresh, c, None)
        self.assertIsNone(other.volume_median_5m)
        self.assertEqual(other.volume_windows, 0)

    async def test_discovery_collects_volume_even_before_first_inspection(self):
        requests = []

        def reply(request):
            requests.append(request.url.host)
            if request.url.host == "api.rugcheck.xyz":
                return httpx.Response(503)
            self.assertEqual(request.url.path, f"/api/v2/networks/solana/pools/{POOL}/trades")
            return httpx.Response(200, json={"data": self.rows})

        async with feeds.MarketFeeds(httpx.MockTransport(reply)) as market:
            market._macros = AsyncMock(return_value=((None, "offline", []),) * 2)
            for lag, total in ((900, 1500), (600, 1000), (300, 3000), (0, 3000)):
                quote = replace(TOKEN, observed_at = NOW - lag, volume_5m=total)
                market._market = AsyncMock(return_value=({MINT: quote}, "offline"))
                with patch.object(feeds, "time", SimpleNamespace(time=lambda: quote.observed_at,
                                                                 monotonic=lambda: 0)):
                    batch = await market.scan([], limit=0 if lag else 1)
                if lag:
                    self.assertEqual(batch.candidates, [])
        self.assertEqual(requests, ["api.rugcheck.xyz", "api.geckoterminal.com"])
        self.assertEqual(batch.candidates[0].volume_median_5m, 1500)
        self.assertEqual(batch.candidates[0].seller_wallets, 2)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.history = VolumeWindows()

    def record(self, offset, total, **changes):
        at = NOW + offset
        return self.history.observe(replace(TOKEN, observed_at=at, volume_5m=total, **changes), at)

    def test_uses_only_nonoverlapping_intervals_and_excludes_current(self):
        self.record(0, 100)
        self.record(299, 90000)
        self.record(300, 110)
        self.record(500, 99999)
        self.record(600, 5000)
        self.assertIsNone(self.record(899, 10)["volume_median_5m"])
        for _ in range(2):
            result = self.record(900, 30000)
            self.assertEqual(result["volume_windows"], 3)
            self.assertEqual(result["volume_median_5m"], 110)

    def test_pool_and_mint_isolation_expiry_and_gaps(self):
        self.record(0, 100)
        self.record(300, 200)
        self.record(900, 500)
        self.assertEqual(self.record(1200, 1000, pair=F)["volume_windows"], 0)
        self.assertEqual(self.record(1200, 1000, mint=F)["volume_windows"], 0)
        self.assertEqual(self.record(1200, 1000)["volume_median_5m"], 200)
        self.assertEqual(self.record(4800, 1000)["volume_windows"], 0)

    def test_invalid_incomplete_or_zero_baselines_do_not_enable_ratios(self):
        for change in ({"source": "mock"}, {"age_minutes": 4.99}, {"age_minutes": None},
                       {"volume_5m": -1}, {"volume_5m": True}, {"volume_5m": float("inf")},
                       {"observed_at": NOW + 1}, {"observed_at": NOW - MAX_AGE - 1}):
            result = self.history.observe(replace(TOKEN, **change), NOW)
            self.assertIsNone(result["volume_windows"])
        self.assertEqual(self.record(300, 0)["volume_windows"], 0)
        self.record(600, 0)
        self.record(900, 500)
        self.assertIsNone(self.record(1200, 5000)["volume_median_5m"])

    def test_conflicts_or_older_snapshots_cannot_pad_history(self):
        self.record(0, 100)
        self.record(300, 200)
        self.record(300, 300)
        self.record(600, 400)
        self.assertIsNone(self.record(300, 200)["volume_windows"])
        self.assertEqual(self.record(900, 1000)["volume_windows"], 2)
