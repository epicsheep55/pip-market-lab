"""Independent, anonymous Web3 discovery, never a trading signal."""
import asyncio
import json
import unittest
from dataclasses import replace
from email.utils import formatdate
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey

from core.models import Candidate
from data import public_context as pc
from data.discovery import SKIP
from live.tokens import USDC, WSOL

NOW = 1_800_000_000


def mint(i):
    return str(Pubkey.from_bytes(i.to_bytes(32, "little")))


TOKEN, DEV = mint(41), mint(42)
BASE = Candidate(TOKEN, "SAMPLE", 1, NOW, notes=("existing",))


def listing(addr=TOKEN, **kwargs):
    return dict({"chainId": "CT_501", "contractAddress": addr, "migrateStatus": 1,
                 "migrateTime": (NOW - 900)*1000}, **kwargs)


def is_usdc(req):
    return req.method == "POST" and "pairAnchorFilter" in json.loads(req.content)


def direct(addr=TOKEN, **kwargs):
    return listing(addr, **dict({"pairAnchorAddress": USDC, "protocol": 1001,
                                "createTime": (NOW - 3 * 86400) * 1000,
                                "migrateTime": (NOW - 2 * 86400) * 1000,
                                "liquidity": "34567.8001234"}, **kwargs))


def active(addr=TOKEN, **kwargs):
    return listing(addr, **dict({"protocols": [1001], "liquidity": "34000",
                                "count5m": "100", "count5mBuy": "60", "count5mSell": "40",
                                "uniqueTrader5m": "45", "percentChange5m": "3.1234",
                                "volume5m": "4000", "volume5mBuy": "2500",
                                "volume5mSell": "1500"}, **kwargs))


def response(req, launches=(), trending=(), social=(), usdc=(), **kwargs):
    if req.url.path.endswith("/social/hype/rank/leaderboard/ai"):
        data = {"leaderBoardList": social}
    elif req.url.path.endswith("/unified/rank/list/ai"):
        data = {"tokens": trending}
    elif is_usdc(req):
        data = usdc
    else:
        data = launches
    return httpx.Response(200, json={"code": "000000", "data": data}, **kwargs)


class Web3Context(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        timer = patch.object(pc, "time")
        self.clock = timer.start()
        self.addCleanup(timer.stop)
        self.clock.monotonic.return_value = 100
        self.clock.time.return_value = NOW

    async def fetch(self, exchange):
        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange)) as client:
            return await pc.market_context(client)

    async def test_no_auth_cookies_identifiers_or_untrusted_fields(self):
        seen = []

        def exchange(request):
            seen.append(request)
            launch = listing(devAddress=DEV, devPosition=2, tagDevWashTrading=1, tagInsiderWashTrading=1,
                             firstTweetTime=(NOW - 1800)*1000, price="999", devRugs=0,
                             socials={"twitter": "https://twitter.com/testcoin?ref=SECRET",
                                      "telegram": "https://t.me/testcoin#SECRET"},
                             description="SECRET", narrativeText={"en": "SECRET"})
            trend = listing(metaInfo={"creatorAddress": DEV}, devTokens=11,
                            volume5m="999", holdersTop10Percent="0")
            social = {"metaInfo": listing(), "socialHypeInfo": {
                "sentiment": "Positive", "tweetList": ["SECRET"], "socialSummaryBrief": "SECRET"}}
            return response(request, [launch], [trend], [social],
                            headers={"set-cookie": "test=SECRET; Path=/"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange),
                                     headers={"x-api-key": "SECRET"}, params={"test": "SECRET"},
                                     cookies={"test": "SECRET"}, auth=("user", "SECRET")) as client:
            ctx = await pc.market_context(client)
        self.assertCountEqual((req.method for req in seen), ["POST", "POST", "GET", "POST"])
        self.assertEqual([json.loads(req.content) for req in seen if is_usdc(req)], [{
            "chainId": "CT_501", "rankType": 30, "protocol": [1001], "limit": 100,
            "liquidityMin": "25000", "pairAnchorFilter": {"CT_501": {"pairAnchorAddress": [USDC]}}
        }])
        for req in seen:
            self.assertEqual((req.url.scheme, req.url.host), ("https", "web3.binance.com"))
            self.assertIn("/public/wallet-direct/", req.url.path)
            self.assertNotIn("SECRET", str(req.url) + str(req.headers) + req.content.decode())
            self.assertFalse(set(req.headers) & {"cookie", "authorization", "x-api-key"})
            self.assertNotIn(TOKEN, req.content.decode())
            if req.method == "POST":
                self.assertEqual(json.loads(req.content)["chainId"], "CT_501")
        self.assertEqual(ctx.leads, (TOKEN,))
        result = ctx.apply(BASE)
        self.assertEqual(result.x_link, "https://x.com/testcoin")
        self.assertEqual(result.tg_link, "https://t.me/testcoin")
        self.assertNotIn("SECRET", repr(ctx) + repr(result))
        self.assertEqual(replace(result, notes=BASE.notes, x_link="", tg_link=""), BASE)
        note = result.notes[-1]
        for part in ("context only", "project X date", "24h social mood positive", "11 tokens",
                     "developer wash trading", "insider wash trading", "developer exit reported"):
            self.assertIn(part, note)
        self.assertLessEqual(len(note), 300)
        self.assertEqual(ctx.apply(result), result)
        for other in (replace(BASE, source="mock"), replace(BASE, mint=mint(1))):
            self.assertIs(ctx.apply(other), other)

    async def test_bad_mints_duplicates_wrong_chains_future_old_or_paused(self):
        bad = [None, "bad", {}, listing("x"*44), listing("0"*43),
               listing(mint(2), chainId="56"), listing(mint(3), migrateStatus=True),
               listing(mint(4), migrateStatus=0), listing(mint(5), migrateTime=(NOW+1)*1000),
               listing(mint(6), migrateTime=NOW), listing(mint(7), migrateTime=(NOW-86401)*1000),
               listing(mint(8)), listing(mint(8)), listing(mint(9), createTime=NOW*1000),
               *map(listing, SKIP)]
        ctx = await self.fetch(lambda req: response(req, [listing(), *bad]))
        self.assertEqual(ctx.leads, (TOKEN,))
        young = await self.fetch(lambda req: response(req, [listing(migrateTime=(NOW-20)*1000)]))
        self.assertEqual(young.leads, ())

    async def test_disagreements_existing_links_and_nulls_stay_unknown(self):
        launch = listing(devAddress=DEV, tagDevWashTrading=None,
                         socials={"twitter": "https://x.com/abc", "telegram": "https://t.me/joinchat/secret"})
        trend = listing(previewLink={"x": ["https://x.com/other"], "telegram": ["https://t.me.evil/name"]},
                        devTokens=82, metaInfo={"creatorAddress": mint(50)})
        social = {"metaInfo": listing(), "socialHypeInfo": {"sentiment": "<script>alert(1)</script>"}}
        ctx = await self.fetch(lambda r: response(r, [launch], [trend], [social]))
        result = ctx.apply(BASE)
        self.assertEqual((result.x_link, result.tg_link), ("", ""))
        self.assertIn("IDs disagree", result.notes[-1])
        for text in ("82", "wash trading", "script", "clean"):
            self.assertNotIn(text, result.notes[-1])
        existing = replace(BASE, x_link="https://x.com/original", creator=mint(81))
        single = await self.fetch(lambda r: response(r, [dict(launch, devPosition=2)]))
        checked = single.apply(existing)
        self.assertEqual(checked.x_link, existing.x_link)
        self.assertIn("ID differs", checked.notes[-1])
        self.assertNotIn("exit reported", checked.notes[-1])

    async def test_strict_lead_budget_and_dex_repricing_required(self):
        ctx = await self.fetch(lambda r: response(r, [listing(mint(i)) for i in range(1, 102)],
                                [listing(mint(i)) for i in range(101, 201)],
                                [{"metaInfo": listing(mint(301))}]))
        self.assertEqual(len(ctx.leads), 30)
        self.assertTrue({mint(1), mint(101), mint(301)}.issubset(ctx.leads))
        self.assertTrue(all(isinstance(i, str) for i in ctx.leads))

    async def test_usdc_requires_coherent_identity_ages_and_reported_depth(self):
        invalid = [
            {"chainId": "56"}, {"protocol": "1001"}, {"protocol": 1009}, {"protocol": True},
            {"pairAnchorAddress": WSOL}, {"pairAnchorAddress": USDC.lower()},
            {"migrateStatus": True}, {"migrateStatus": 0}, {"migrateStatus": None},
            {"createTime": None}, {"createTime": (NOW - 601) * 1000},
            {"migrateTime": (NOW - 599) * 1000}, {"migrateTime": (NOW + 60) * 1000},
            {"migrateTime": (NOW - 7 * 86400 - 1) * 1000, "createTime": (NOW - 8 * 86400)*1000},
            {"liquidity": "24999.99999999999999999"}, {"liquidity": "NaN"},
            {"liquidity": "1e999"}, {"liquidity": None}, {"liquidity": True},
            {"liquidity": 10**1000}, {"liquidity": []},
        ]
        banned = [direct(mint(i + 100), **bad) for i, bad in enumerate(invalid)]
        first = direct(liquidity="25000", migrateTime=(NOW - 600) * 1000, devRugs=0,
                       socials={"twitter": "https://x.com/EXTERNAL"}, price="12345")
        last = direct(mint(42), migrateTime=(NOW - 7 * 86400) * 1000,
                      createTime=(NOW - 8 * 86400) * 1000)
        ctx = await self.fetch(lambda req: response(req, usdc=[
            first, last, *banned, direct(mint(43)), direct(mint(43)), direct("???"),
            *map(direct, SKIP)]))
        self.assertEqual(ctx.leads, (TOKEN, mint(42)))
        self.assertIn("USDC 2 leads", ctx.status)
        self.assertEqual(ctx._profiles, {})
        self.assertIs(ctx.apply(BASE), BASE)

    async def test_priority_seeks_5m_direction_breadth_without_turning_aggregates_into_facts(self):
        invalid = [
            {"volume5m": "0"}, {"volume5m": "1000", "volume5mBuy": "520", "volume5mSell": "400"},
            {"volume5mBuy": "1800", "volume5mSell": "2200"},
            {"volume5mBuy": "3800", "volume5mSell": "200"}, {"volume5mSell": None},
            {"count5m": "101"}, {"count5mBuy": "51", "count5mSell": "49"},
            {"count5mBuy": 86, "count5mSell": 14}, {"count5mBuy": "60.1"},
            {"count5m": 19, "count5mBuy": 11, "count5mSell": 8},
            {"count5m": "NaN"}, {"count5m": True}, {"count5m": "99999999999999999999999"},
            {"percentChange5m": "-0.1"}, {"percentChange5m": "25.01"}, {"percentChange5m": None},
            {"liquidity": 24999}, {"uniqueTrader5m": "9"}, {"uniqueTrader5m": "101"},
            {"uniqueTrader5m": "25.5"}, {"uniqueTrader5m": None}, {"uniqueTrader5m": True},
        ]
        for bad in invalid:
            with self.subTest(fields=bad):
                self.assertIsNone(pc._flow_rank(active(**bad)))
        self.assertIsNotNone(pc._flow_rank(active(
            liquidity=25000, count5m=100, count5mBuy=52, count5mSell=48, uniqueTrader5m=10,
            volume5m="1000", volume5mBuy=520, volume5mSell=480, percentChange5m=0)))
        self.assertIsNotNone(pc._flow_rank(active(
            count5mBuy=85, count5mSell=15, volume5mBuy=3600, volume5mSell=400, percentChange5m=25)))

    async def test_new_priority_slots_share_one_budget_and_keep_source_diversity(self):
        launch = [listing(mint(i)) for i in range(1, 51)]
        trending = [listing(mint(i)) for i in range(101, 151)]
        trending += [
            active(mint(151), uniqueTrader5m=70, protocols=[]),
            active(mint(152), uniqueTrader5m=11), active(mint(153), uniqueTrader5m=64),
            active(mint(154), uniqueTrader5m=81), active(mint(155), uniqueTrader5m=73),
            active(mint(156), uniqueTrader5m=99, volume5mBuy="0"),
        ]
        social = [{"metaInfo": listing(mint(i))} for i in range(201, 207)]
        native = [direct(mint(i)) for i in (1, 102, 301, 302, 303, 304)]
        ctx = await self.fetch(lambda req: response(req, launch, trending, social, native))
        ids = [*range(1, 13), *range(101, 109), *range(201, 205), 301, 302, 303, 154, 155, 153]
        self.assertEqual(ctx.leads, tuple(mint(i) for i in ids))
        self.assertEqual(len(set(ctx.leads)), 30)
        baseline = replace(BASE, mint=mint(154))
        self.assertEqual(ctx.apply(baseline), baseline)
        unchanged = await self.fetch(lambda req: response(req, launch, trending[:20], social))
        original = [*range(1, 19), *range(101, 109), *range(201, 205)]
        self.assertEqual(unchanged.leads, tuple(mint(i) for i in original))

    async def test_native_hint_cannot_replace_deeper_sol_pool_or_fill_migration(self):
        from data.feeds import MarketFeeds
        from tests.test_feeds import pair
        calls = []
        def exchange(req):
            if req.url.host == "web3.binance.com":
                return response(req, usdc=[direct()])
            if req.url.path.startswith("/tokens/"):
                calls.append(req.url.path.rsplit("/", 1)[1])
                return httpx.Response(200, json=[
                    pair(TOKEN, pairAddress=mint(414), dexId="pumpswap",
                         quoteToken={"address": USDC}, liquidity={"usd": 25000}),
                    pair(TOKEN, pairAddress=mint(415), dexId="pumpswap",
                         quoteToken={"address": WSOL}, liquidity={"usd": 25001}),
                ])
            return httpx.Response(200, json={"data": []} if req.url.host == "api.geckoterminal.com" else [])
        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            quotes, _ = await feeds._market([])
            self.assertEqual(calls, [TOKEN])
            token = feeds.context.apply(quotes[TOKEN])
            self.assertEqual((token.pair, token.quote_mint), (mint(415), WSOL))
            self.assertIsNone(token.migration_verified)
            self.assertFalse(token.creator)
            self.assertIsNone(token.whale_wallets)
            self.assertIs(token.quote_full, False)
            self.assertIsNone(token.quote_at)

    async def test_feed_fetches_independent_prices_and_keeps_missing_evidence_missing(self):
        from data.feeds import MarketFeeds
        from tests.test_feeds import pair, respond
        held, missing = mint(80), mint(81)
        calls = []

        def exchange(req):
            calls.append((req.url.host, req.url.path))
            if req.url.host == "web3.binance.com":
                launch = listing(price="111", devPosition=2, devAddress=DEV,
                                 socials={"telegram": "https://t.me/project"})
                return response(req, [launch, listing(held), listing(missing)])
            if req.url.path.startswith("/token-"):
                return httpx.Response(200, json=[])
            if req.url.path.startswith("/tokens/"):
                requested = req.url.path.split("/")[-1].split(",")
                return httpx.Response(200, json=[pair(m) for m in requested if m != missing])
            return respond(req)

        async def inspected(c):
            return c

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            with patch.object(feeds, "_inspect", inspected):
                batch = await feeds.scan([held])
            self.assertIn("3 leads", batch.sources["Binance Web3"])
            self.assertEqual(batch.marks, {TOKEN: .04, held: .04})
            self.assertEqual(len(batch.candidates), 1)
            candidate = batch.candidates[0]
            self.assertEqual(candidate.mint, TOKEN)
            self.assertEqual(candidate.tg_link, "https://t.me/project")
            self.assertIn("context only", candidate.notes[-1])
            self.assertEqual(candidate.creator, "")
            for field in ("tg_mentions", "dev_rugs", "dev_dumps", "x_mentions", "migration_verified"):
                self.assertIsNone(getattr(candidate, field))
            calls.clear()
            await feeds.reprice([held])
            self.assertEqual(calls, [("api.dexscreener.com", "/tokens/v1/solana/" + held)])

    async def test_concurrent_cache_ttl_and_client_separation(self):
        seen = []

        async def exchange(req):
            seen.append(req)
            await asyncio.sleep(0)
            return response(req, [listing()])
        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange)) as client:
            contexts = await asyncio.gather(*(pc.market_context(client) for _ in range(6)))
            self.assertTrue(all(ctx is contexts[0] for ctx in contexts))
            self.assertEqual(len(seen), 4)
            self.clock.monotonic.return_value += 179
            self.assertIs(await pc.market_context(client), contexts[0])
            self.clock.monotonic.return_value += 1
            self.assertIs(contexts[0].apply(BASE), BASE)
            self.assertIsNot(await pc.market_context(client), contexts[0])
            self.assertEqual(len(seen), 7)
            self.assertEqual(sum(map(is_usdc, seen)), 1)
        await self.fetch(exchange)
        self.assertEqual(len(seen), 11)
        self.assertEqual(sum(map(is_usdc, seen)), 2)

    async def test_usdc_id_cache_expires_independently_and_drops_ids_after_failure(self):
        seen = []
        def exchange(req):
            seen.append(req)
            if is_usdc(req) and sum(map(is_usdc, seen)) > 1:
                return httpx.Response(503)
            return response(req, launches=[listing(mint(82))], usdc=[direct()])
        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange)) as client:
            first = await pc.market_context(client)
            self.assertEqual(first.leads, (mint(82), TOKEN))
            self.clock.monotonic.return_value += 200
            self.assertEqual((await pc.market_context(client)).leads, first.leads)
            self.assertEqual(len(seen), 7)
            self.clock.monotonic.return_value += 160
            self.assertEqual((await pc.market_context(client)).leads, (mint(82),))
            self.assertEqual(len(seen), 7)
            self.clock.monotonic.return_value += 20
            after = await pc.market_context(client)
            self.assertEqual(after.leads, (mint(82),))
            self.assertIn("USDC HTTP 503", after.status)
            self.assertEqual(len(seen), 11)
            self.assertEqual(sum(map(is_usdc, seen)), 2)
            self.clock.monotonic.return_value += 180
            self.assertEqual((await pc.market_context(client)).leads, (mint(82),))
            self.assertEqual(len(seen), 14)

    async def test_usdc_rate_limit_applies_to_every_binance_route(self):
        calls = []
        def exchange(req):
            calls.append(req)
            if is_usdc(req):
                return httpx.Response(429, headers={"retry-after":"800"}, text="SECRET")
            return response(req, [listing()])
        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange)) as client:
            ctx = await pc.market_context(client)
            self.assertEqual(ctx.leads, (TOKEN,))
            self.assertIn("USDC HTTP 429", ctx.status)
            self.assertNotIn("SECRET", ctx.status)
            self.clock.monotonic.return_value += 799
            self.assertFalse((await pc.market_context(client)).leads)
            self.assertEqual(len(calls), 4)
            self.clock.monotonic.return_value += 1
            await pc.market_context(client)
            self.assertEqual(len(calls), 8)

    async def test_rate_limits_hold_across_routes_without_retaining_stale_leads(self):
        seen = []

        def exchange(req):
            seen.append(req)
            if req.method == "GET":
                return httpx.Response(429, headers={"retry-after": "600"}, text="SECRET")
            return response(req, [listing()])

        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange)) as client:
            ctx = await pc.market_context(client)
            self.assertIn("HTTP 429", ctx.status)
            self.assertNotIn("SECRET", ctx.status)
            self.assertEqual(ctx.leads, (TOKEN,))
            self.clock.monotonic.return_value += 181
            self.assertEqual((await pc.market_context(client)).leads, ())
            self.assertEqual(len(seen), 4)
            self.clock.monotonic.return_value += 419
            await pc.market_context(client)
            self.assertEqual(len(seen), 8)

    async def test_no_redirect_or_retry_after_denial(self):
        seen = []

        def exchange(req):
            seen.append(req.url.host)
            if req.method == "GET":
                return httpx.Response(302, headers={"location": "https://example.invalid/"})
            return httpx.Response(451)

        async with httpx.AsyncClient(transport=httpx.MockTransport(exchange), follow_redirects=True) as client:
            ctx = await pc.market_context(client)
            self.assertEqual(ctx.leads, ())
            self.assertIn("HTTP 302", ctx.status)
            self.clock.monotonic.return_value += 100_000
            self.assertEqual((await pc.market_context(client)).leads, ())
            self.assertEqual(seen, ["web3.binance.com"]*4)

    async def test_bad_json_dates_oversize_and_provider_failure_do_not_expose_rows(self):
        for headers in ({"date": formatdate(NOW - 121)}, {"date": formatdate(NOW + 40)},
                        {"age": "121"}, {"age": "-1"}, {"date": "bad"}):
            ctx = await self.fetch(lambda req: response(req, [listing()], headers=headers))
            self.assertEqual(ctx.leads, ())
        for resp in (httpx.Response(200, json={"code": "000000", "data": "SECRET"}),
                     httpx.Response(200, json={"code": "000000", "success": False, "data": [listing()]}),
                     httpx.Response(200, json={"code": "000000", "data": [listing()], "extra": "!"*1_000_000}),
                     httpx.Response(200, content=b'{', headers={"content-type": "application/json"})):
            ctx = await self.fetch(lambda req: resp)
            self.assertEqual(ctx.leads, ())
            self.assertNotIn("SECRET", ctx.status)

    async def test_optional_requests_timeout_together_and_cancel_propagates(self):
        async def stuck(_):
            await asyncio.Event().wait()
        with patch.object(pc, "_TIMEOUT", 0.01):
            ctx = await asyncio.wait_for(self.fetch(stuck), 0.5)
        self.assertEqual(ctx.leads, ())
        self.assertIn("timeout", ctx.status)
        async def cancelled(_):
            raise asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.fetch(cancelled)
