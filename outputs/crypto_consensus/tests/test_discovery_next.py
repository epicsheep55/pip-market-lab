"""Offline DEX discovery and pool-selection regressions."""
import unittest
from random import Random
from unittest.mock import AsyncMock, patch

import httpx

from data import feeds
from tests.test_discovery import NOW, mint
from tests.test_feeds import pair


def original_selection(rows, requested):
    """Expand every valid pair as the previous scanner did."""
    best = {}
    for row in feeds._rows(rows):
        c = feeds._quote(row, NOW)
        if c and c.mint in requested:
            previous = best.get(c.mint)
            if not previous or (c.liquidity_usd or 0) > (previous.liquidity_usd or 0):
                best[c.mint] = c
    return best


class PoolChoice(unittest.TestCase):
    def test_filter_before_expansion_preserves_deepest_valid_pool_and_first_tie(self):
        first, second, unknown = mint(1), mint(2), mint(3)
        winner = pair(first, pairAddress=mint(4), liquidity={"usd": "50000"}, priceUsd="0.12")
        rows = [
            None, {}, {"baseToken": []}, pair(unknown),
            pair(first, liquidity={"usd": 1}),
            pair(second, liquidity={"usd": None}),
            pair(second, liquidity={"usd": 0}, priceUsd=2),
            pair(first, liquidity={"usd": 70000}, priceUsd="NaN"),
            pair(first, liquidity={"usd": 70000}, chainId="ethereum"),
            pair(first, liquidity={"usd": 70000}, pairAddress="bad"),
            winner, pair(first, liquidity={"usd": 50000}, priceUsd=3),
        ]
        requested = [second, first]
        selected = feeds._deepest_quotes(rows, requested, NOW)
        self.assertEqual(list(selected), [first, second])
        self.assertEqual(selected[first], feeds._quote(winner, NOW))
        self.assertIsNone(selected[second].liquidity_usd)
        self.assertEqual(selected, original_selection(rows, requested))
        for malformed in (None, {}, "unexpected"):
            self.assertEqual(feeds._deepest_quotes(malformed, requested, NOW), {})

    def test_duplicate_symbols_mixed_depths_and_invalid_prices_match_original(self):
        random = Random(42)
        mints = [mint(i) for i in range(1, 41)]
        amounts = [None, 0, True, False, -1, 100, "20000", "NaN", "inf", 50000, 1e18]
        for _ in range(12):
            rows = [pair(random.choice(mints), priceUsd=random.choice(amounts),
                         pairAddress=mint(i + 100), liquidity={"usd": random.choice(amounts)})
                    for i in range(150)]
            expected = original_selection(rows, mints[:30])
            actual = feeds._deepest_quotes(rows, mints[:30], NOW)
            self.assertEqual(list(actual.items()), list(expected.items()))

    def test_30_mints_and_180_rows_expand_exactly_30_candidates(self):
        all_ids = [mint(i) for i in range(1, 37)]
        rows = [pair(m, liquidity={"usd": depth}, pairAddress=mint(depth + 20))
                for depth in range(100, 105) for m in all_ids]
        expected = original_selection(rows, all_ids[:30])
        with patch.object(feeds, "token_links", wraps=feeds.token_links) as links:
            selected = feeds._deepest_quotes(rows, all_ids[:30], NOW)
        self.assertEqual(len(rows), 180)
        self.assertEqual(links.call_count, 30)
        self.assertEqual(selected, expected)


class DiscoveryBudget(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected provider request"))))

    async def test_stop_at_30_unique_non_skipped_solana_profiles(self):
        class BeyondLimit(dict):
            def get(self, *args):
                raise AssertionError("parsed after the thirtieth valid mint")

        wanted = [mint(i) for i in range(1, 31)]
        rows = [None, [], {}, {"chainId": "ethereum", "tokenAddress": mint(99)}]
        rows.extend({"chainId": "solana", "tokenAddress": m}
                    for m in ["invalid", *feeds.SKIP, *wanted[:3], *wanted])
        rows.append(BeyondLimit())
        self.market._fetch = AsyncMock(return_value=(rows, NOW, "OK"))
        self.assertEqual(await self.market._discover("profiles"), (wanted, "30"))
        self.market._fetch.assert_awaited_once()
        self.market._fetch.return_value = (None, None, "HTTP 429")
        self.assertEqual(await self.market._discover("boosts"), ([], "HTTP 429"))

    async def test_overlapping_pages_quote_once_per_mint_and_refresh_held_separately(self):
        first, second, held = mint(1), mint(2), mint(3)
        calls = []
        async def fetch(url, *args, **kwargs):
            if "/token-" in url:
                return [{"chainId": "solana", "tokenAddress": m}
                        for m in (first, first, second, held)], NOW, "OK"
            self.assertIn("/tokens/v1/solana/", url)
            ids = url.rsplit("/", 1)[1].split(",")
            calls.append(ids)
            return [pair(m) for m in ids], NOW, "OK"

        self.market._fetch = fetch
        self.market._gecko = AsyncMock(return_value=({first: NOW}, "1"))
        with patch.object(feeds, "market_context", AsyncMock(return_value=feeds.PublicContext())):
            quotes, _ = await self.market._market([held])
            await self.market.reprice([held, held])
        self.assertEqual(list(quotes), [first, second])
        self.assertEqual(calls, [[first, second], [held]])
