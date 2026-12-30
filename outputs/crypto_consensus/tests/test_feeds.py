"""Offline HTTP fixtures: no DNS, trading accounts, or credentials required."""
import time
import unittest
from dataclasses import replace
from unittest.mock import AsyncMock, patch

import httpx

from core.models import Candidate
from data.feeds import MarketFeeds, SPL, SPL_2022, _audit, _quote, _rank, _trend

MINT, POOL, VAULT, HELD = (ch * 44 for ch in "ABCD")


def pair(mint=MINT, **fields):
    return {
        "baseToken": {"address": mint, "symbol": "DEMO"}, "chainId": "solana",
        "pairAddress": POOL, "priceUsd": "0.04", "liquidity": {"usd": 25000},
        "pairCreatedAt": (time.time() - 3600) * 1000, "volume": {"m5": 100, "h1": 1100},
        "priceChange": {"m5": 1}, "txns": {"m5": {"buys": 7, "sells": 3}}, **fields,
    }


def report():
    return {
        "mint": MINT, "tokenProgram": SPL, "score_normalised": 15,
        "token": {"mintAuthority": None, "freezeAuthority": None, "isInitialized": True, "supply": 10**9},
        "risks": [], "rugged": False, "creator": "E" * 44,
        "markets": [{
            "mintA": MINT, "pubkey": POOL, "liquidityA": VAULT,
            "liquidityAAccount": {"owner": POOL, "mint": MINT},
            "lp": {"lpLockedPct": 100, "lpLockedUSD": 20000, "lpUnlocked": 0},
        }],
        "topHolders": [
            {"owner": POOL, "address": VAULT, "pct": 20},
            *[{"owner": ch * 44, "pct": 1} for ch in "EFGHJKLMNPQR"],
            {"owner": "E" * 44, "pct": 1.5},
        ],
    }


def candles():
    end = int(time.time() // 300) * 300
    rows = [[end - i * 300, 98, 102, 100, 100, 21] for i in range(289)]
    rows[0][4] = 102
    return rows


def klines(symbol):
    rows = []
    for t, low, high, op, close, vol in reversed(candles()):
        if symbol == "USDCUSDT":
            low, high, op, close = .999, 1.001, 1, 1
        rows.append([t * 1000, str(op), str(high), str(low), str(close), str(vol),
                     t * 1000 + 299999, "200", 10, "2", "10", "0"])
    return rows


def fallback_response(req):
    if req.url.host == "data-api.binance.vision":
        return httpx.Response(200, json=klines(req.url.params["symbol"]))
    if req.url.host == "api.coingecko.com":
        return httpx.Response(200, json={"usd-coin": {"usd": 1, "last_updated_at": int(time.time()) - 5}})
    if req.url.path.endswith("/candles"):
        return httpx.Response(503)
    return respond(req)


def respond(request):
    path = request.url.path
    if path.endswith(("/new_pools", "/trending_pools")):
        return httpx.Response(200, json={"data": []})
    if path.startswith("/token-"):
        return httpx.Response(200, json=[{"chainId": "solana", "tokenAddress": MINT}])
    if path.startswith("/tokens/v1/solana/"):
        mint = path.split("/")[-1]
        # Deliberately add a smaller pool and an unrequested mint.
        return httpx.Response(200, json=[
            pair(mint), pair(mint, liquidity={"usd": 100}, priceUsd=9), pair("X" * 44)])
    if path.endswith("/report"):
        return httpx.Response(200, json=report())
    if path.endswith("/OHLC"):
        return httpx.Response(503)
    if path.endswith("/candles"):
        return httpx.Response(200, json=candles())
    raise AssertionError(f"Unexpected request: {path}")


class LiveApiShape(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        async def no_auxiliary(client, c, *args):
            return c

        self.enrich = self.enterContext(patch("data.feeds.enrich", AsyncMock(side_effect=no_auxiliary)))

    async def test_profiles_boosts_deduplicate_and_held_independent(self):
        async with MarketFeeds(httpx.MockTransport(respond)) as feeds:
            batch = await feeds.scan([HELD, HELD])
        self.assertEqual(batch.marks, {MINT: 0.04, HELD: 0.04})
        self.assertEqual(batch.pairs, {MINT: POOL, HELD: POOL})
        self.assertLessEqual(batch.marks_at, time.time())
        self.assertEqual(len(batch.candidates), 1)
        c = batch.candidates[0]
        self.assertEqual(c.mint, MINT)
        self.assertEqual((c.top10_pct, c.largest_pct), (11.5, 2.5))
        self.assertTrue(c.contract_safe and c.freeze_disabled and c.mint_disabled)
        self.assertEqual(c.lp_locked_pct, 100)
        self.assertEqual(c.volume_5m, 100)
        self.assertEqual(c.change_5m, 1)
        self.assertEqual((c.buys_5m, c.sells_5m), (7, 3))
        self.assertAlmostEqual(c.btc_change_pct, 2)
        self.assertAlmostEqual(c.sol_change_pct, 2)
        self.assertAlmostEqual(c.volatility_pct, 4)
        self.assertEqual(batch.sources["SOL"], "Coinbase")
        self.assertEqual(set(batch.charts), {"BTC", "SOL"})
        for chart in batch.charts.values():
            self.assertEqual(len(chart), 288)
            self.assertEqual(chart[-1][1:], [100, 102, 98, 102, 21])
            self.assertTrue(all(b[0] - a[0] == 300 for a, b in zip(chart, chart[1:])))
        self.assertEqual({row["mint"] for row in batch.ticker}, {MINT, HELD})
        self.assertEqual(batch.ticker[0], dict(mint=MINT, symbol="DEMO", price=0.04,
                                             change_5m=1, change_1h=None,
                                             liquidity_usd=25000, volume_5m=100))
        self.enrich.assert_awaited_once()

    async def test_reprice_tracks_pool_change_even_at_an_identical_price(self):
        other = "Y" * 44
        def changed(_):
            return httpx.Response(200, json=[pair(), pair(pairAddress=other, liquidity={"usd": 30000})])

        async with MarketFeeds(httpx.MockTransport(changed)) as feeds:
            batch = await feeds.reprice([MINT])
        self.assertEqual(batch.marks, {MINT: .04})
        self.assertEqual(batch.pairs, {MINT: other})
        self.assertEqual(batch.depths, {MINT: 30000})
        self.assertEqual(batch.quote_times[MINT], batch.marks_at)

    async def test_kraken_charts_reuse_macro_payload_and_correct_volume_column(self):
        requests = []

        def handler(req):
            requests.append(req.url.path)
            if req.url.path.endswith("/OHLC"):
                rows = [[t, str(op), str(hi), str(lo), str(cl), "99.5", "42", 8]
                        for t, lo, hi, op, cl, _ in reversed(candles())]
                if req.url.params["pair"] == "SOLUSD":
                    rows[-1][6] = "NaN"
                    return httpx.Response(200, json={"error": [], "result": {"SOLUSD": rows}})
                return httpx.Response(200, json={"error": [], "result": {"XXBTZUSD": rows}})
            return respond(req)

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([])
        self.assertEqual(sum(path.endswith("/OHLC") for path in requests), 2)
        self.assertFalse(any(path.endswith("/candles") for path in requests))
        self.assertEqual(set(batch.charts), {"BTC"})
        self.assertEqual(batch.charts["BTC"][-1][1:], [100, 102, 98, 102, 42])
        self.assertAlmostEqual(batch.candidates[0].sol_change_pct, 2)

    async def test_public_binance_fallback_shared_peg_checks_and_label(self):
        calls = []

        def handler(req):
            self.assertEqual(req.method, "GET")
            self.assertNotIn("authorization", req.headers)
            self.assertNotIn("x-mbx-apikey", req.headers)
            if req.url.host == "data-api.binance.vision":
                self.assertEqual(req.url.path, "/api/v3/klines")
                self.assertEqual(req.url.params["interval"], "5m")
                self.assertEqual(req.url.params["limit"], "289")
                calls.append(req.url.params["symbol"])
            elif req.url.host == "api.coingecko.com":
                calls.append("USD")
            return fallback_response(req)

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([])
        self.assertCountEqual(calls, ["USDCUSDT", "BTCUSDC", "SOLUSDC", "USD"])
        self.assertEqual(set(batch.charts), {"BTC", "SOL"})
        for sym, bars in batch.charts.items():
            self.assertEqual(batch.sources[sym], "Binance USDC")
            self.assertEqual(len(bars), 288)
            self.assertEqual(bars[-1][1:], [100, 102, 98, 102, 21])
            self.assertLessEqual(bars[-1][0], time.time())
        self.assertAlmostEqual(batch.candidates[0].btc_change_pct, 2)
        self.assertAlmostEqual(batch.candidates[0].volatility_pct, 4)
        self.assertLessEqual(batch.candidates[0].macro_at, time.time() - 5)

    async def test_binance_fills_only_missing_symbol_for_monitoring(self):
        def handler(req):
            if req.url.path.endswith("/BTC-USD/candles"):
                return respond(req)
            self.assertNotEqual(req.url.params.get("symbol"), "BTCUSDC")
            return fallback_response(req)

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([])
            self.assertEqual(batch.sources["BTC"], "Coinbase")
            self.assertEqual(batch.sources["SOL"], "Binance USDC")

    async def test_binance_requires_current_peg_and_complete_valid_klines(self):
        for error in ("USD depeg", "USD stale", "USDT depeg", "bad time", "bad volume", "no trades"):
            with self.subTest(error=error):
                def handler(req):
                    if req.url.host == "api.coingecko.com":
                        age = 200 if error == "USD stale" else 3
                        usd = 1.01 if error == "USD depeg" else 1
                        return httpx.Response(200, json={"usd-coin": {
                            "usd": usd, "last_updated_at": int(time.time()) - age}})
                    if req.url.host == "data-api.binance.vision":
                        sym = req.url.params["symbol"]
                        rows = klines(sym)
                        if error == "USDT depeg" and sym == "USDCUSDT":
                            rows[70][3] = "0.95"
                        if error == "bad time":
                            rows[-1][6] = 0
                        if error == "bad volume":
                            rows[-1][5] = "NaN"
                        if error == "no trades":
                            rows[-2][8] = 0
                        return httpx.Response(200, json=rows)
                    return fallback_response(req)

                async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
                    batch = await feeds.scan([])
                self.assertEqual(batch.charts, {})
                self.assertIsNone(batch.candidates[0].macro_at)

    async def test_binance_restriction_or_ban_stops_further_requests(self):
        for status in (403, 418, 429, 451):
            with self.subTest(status=status):
                calls = []

                def handler(req):
                    calls.append(req.url.host)
                    return httpx.Response(status, headers={"Retry-After": "172800"})

                async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
                    self.assertIsNone((await feeds._binance("BTC"))[0])
                    self.assertIsNone((await feeds._binance("BTC"))[0])
                    self.assertEqual(calls, ["data-api.binance.vision"])
                    self.assertGreater(feeds.cooldown[calls[0]] - time.monotonic(), 172790)

    async def test_ticker_is_bounded_and_independent_of_trading_selection(self):
        mints = [ch * 44 for ch in "ABCDEFGHJKLMNPQRST"]

        def handler(req):
            if req.url.path.startswith("/token-"):
                return httpx.Response(200, json=[{"chainId": "solana", "tokenAddress": mint}
                                                 for mint in mints])
            if req.url.path.startswith("/tokens/"):
                return httpx.Response(200, json=[
                    pair(mint, liquidity={"usd": i // 2 + 100}, volume={"m5": i})
                    for i, mint in enumerate(mints)])
            return respond(req)

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([], limit=0)
        self.assertEqual([row["mint"] for row in batch.ticker], list(reversed(mints))[:15])
        self.assertEqual(batch.marks, {})
        self.assertEqual(batch.candidates, [])
        self.enrich.assert_not_awaited()

    async def test_held_survives_malformed_profiles_and_macro_outage(self):
        def handler(req):
            if req.url.path.endswith(HELD):
                return respond(req)
            return httpx.Response(200, text="not JSON")

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([HELD])
        self.assertEqual(batch.marks, {HELD: 0.04})
        self.assertEqual(batch.candidates, [])
        self.assertEqual(batch.charts, {})
        self.assertIn("JSONDecodeError", batch.sources["DexScreener"])

    async def test_no_fake_approval_on_failures(self):
        def handler(req):
            if req.url.path.endswith("/report"):
                return httpx.Response(200, json={**report(), "mint": HELD})
            if req.url.path.endswith(("/candles", "/klines", "/simple/price")):
                raise httpx.ReadTimeout("timeout")
            return respond(req)

        self.enrich.side_effect = TimeoutError()
        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            c = (await feeds.scan([])).candidates[0]
        self.assertIsNone(c.audit_at)
        self.assertIsNone(c.contract_safe)
        self.assertIsNone(c.macro_at)
        self.assertIsNone(c.whale_wallets)
        self.assertEqual(len(c.notes), 2)

    async def test_stale_market_quotes_dropped(self):
        def handler(req):
            if req.url.path.startswith("/tokens/"):
                return httpx.Response(200, json=[pair()], headers={"Age": "121"})
            return respond(req)

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            batch = await feeds.scan([])
        self.assertEqual(batch.marks, {})
        self.assertEqual(batch.candidates, [])
        self.assertEqual(batch.ticker, [])
        self.assertIn("stale", batch.sources["DexScreener"])

    async def test_rate_limits_back_off(self):
        requests = []

        def handler(req):
            requests.append(req)
            return httpx.Response(429, headers={"Retry-After": "10"})

        async with MarketFeeds(httpx.MockTransport(handler)) as feeds:
            self.assertEqual((await feeds._quotes([MINT]))[1], "HTTP 429")
            self.assertEqual((await feeds._quotes([MINT]))[1], "cooldown")
        self.assertEqual(len(requests), 1)


class DataQuality(unittest.TestCase):
    c = Candidate(MINT, "DEMO", 1.0, 1.0, pair=POOL)

    def test_unrelated_pool_and_ambiguous_vault_not_exempt(self):
        r = report()
        r["markets"][0]["pubkey"] = HELD
        c = _audit(self.c, r, 123)
        self.assertIsNone(c.lp_locked_pct)
        self.assertEqual(c.largest_pct, 20)
        r = report()
        r["markets"][0]["lp"]["lpLockedPct"] = 90
        self.assertEqual(_audit(self.c, r, 123).largest_pct, 20)

    def test_missing_fields_and_unknown_program_never_become_safe(self):
        r = report()
        del r["token"]["mintAuthority"]
        r["tokenProgram"] = "unknown"
        r["freezeAuthority"] = MINT
        r["topHolders"] = r["topHolders"][:2]
        c = _audit(self.c, r, 123)
        self.assertIsNone(c.mint_disabled)
        self.assertFalse(c.freeze_disabled)
        self.assertIsNone(c.top10_pct)
        self.assertIsNone(c.largest_pct)
        self.assertFalse(c.contract_safe)

    def test_contradictory_lock_and_zeroed_holder_records_fail_closed(self):
        r = report()
        r["markets"][0]["lp"]["lpUnlocked"] = 20
        r["topHolders"][1]["pct"] = 0
        c = _audit(self.c, r, 123)
        self.assertIsNone(c.lp_locked_pct)
        self.assertIsNone(c.top10_pct)
        self.assertIsNone(c.largest_pct)

    def test_danger_flags_and_active_extensions(self):
        for fields in ({"rugged": True}, {"risks": [{"level": "danger"}]}, {"score_normalised": 36},
                       {"tokenProgram": SPL_2022, "token_extensions":
                           {"nonTransferable": False, "permanentDelegate": MINT}}):
            self.assertFalse(_audit(self.c, {**report(), **fields}, 123).contract_safe)

    def test_kraken_and_incomplete_macro_data(self):
        rows = [[t, op, hi, lo, cl] for t, lo, hi, op, cl, _ in reversed(candles())]
        doc = {"error": [], "result": {"XXBTZUSD": rows}}
        change, spread, _ = _trend(doc, "Kraken", "BTC", time.time())
        self.assertAlmostEqual(change, 2)
        self.assertAlmostEqual(spread, 4)
        rows.pop(7)
        with self.assertRaises(ValueError):
            _trend(doc, "Kraken", "BTC", time.time())

    def test_rank_and_bad_market_prices(self):
        c = _quote(pair(), time.time())
        self.assertGreater(_rank(c), _rank(replace(c, age_minutes=2, volume_5m=1e8)))
        self.assertGreater(_rank(c), _rank(replace(c, liquidity_usd=900, volume_5m=1e8)))
        self.assertGreater(_rank(c), _rank(replace(c, volume_1h=4400)))
        for bad in ("NaN", "-inf", True, 0, -0.02, [], {}):
            self.assertIsNone(_quote(pair(priceUsd=bad), time.time()))
