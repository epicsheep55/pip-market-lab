"""Offline acceptance path. The network is a fixture and the book cannot place orders."""
import asyncio
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from core import pipeline
from core.models import Candidate
from core.storage import read
from core.voting_engine import VotingEngine
from core.workers import VoterPool
from data import (creator, entry_quotes, evidence, feeds, market_checks, migration,
                  public_context, social, tg_stream, weir, weir_quota)
from live.tokens import USDC
from tests import test_creator as launches, test_weir as posts
from tests.test_balance_votes import _funded
from tests.test_entry_quotes import MIN_BACK, MIN_TOKENS, _response
from tests.test_feeds import pair, report
from tests.test_flow_evidence import event
from tests.test_migration import MINT, SLOT, USDC_POOL, fixture
from tests.test_tg_public import _ID, _LINK, _TOKEN

NOW = posts.NOW
BOOK = _funded("8.27", cash=7.68, armed=True, authorized=True, pending=False,
               mode="live", stale=[], history=[])


def iso(seconds):
    return datetime.fromtimestamp(NOW - seconds, UTC).isoformat()


def pool():
    return pair(MINT, pairAddress=USDC_POOL, priceUsd="0.034", dexId="pumpswap",
                quoteToken={"address": USDC}, pairCreatedAt=(NOW - 3600) * 1000,
                volume={"m5": 3000, "h1": 15500},
                txns={"m5": {"buys": 12, "sells": 8}},
                info={"socials": [{"type": "telegram", "url": _LINK}]})


def issuer():
    audit = report()
    market = audit["markets"][0]
    market.update(mintA=MINT, pubkey=USDC_POOL)
    market["liquidityAAccount"].update(mint=MINT, owner=USDC_POOL)
    audit["topHolders"][0]["owner"] = USDC_POOL
    return dict(audit, mint=MINT, creator=launches.OWNER, detectedAt=iso(3600), events=[])


def tape():
    # 3 accumulating wallets at $300 each, $1,800 total buys and $1,200 sells.
    values = [300] * 3 + [100] * 9 + [-150] * 8
    return [event(i, launches.address(20 + i), amount, pool_address=USDC_POOL,
                  from_token_address=USDC if amount > 0 else MINT,
                  to_token_address=MINT if amount > 0 else USDC,
                  block_timestamp=iso(5 * i),
                  **{"price_to_in_usd" if amount > 0 else "price_from_in_usd":
                     str(.034 - .000015 * i)})
            for i, amount in enumerate(values, 1)]


class ConnectedPaths(unittest.IsolatedAsyncioTestCase):
    def isolate(self, folder):
        from data import jupiter_leads

        # Keep the processes' heartbeat clocks and event loop on real time.
        clock = SimpleNamespace(time=lambda: NOW, monotonic=time.monotonic)
        for module in (creator, entry_quotes, evidence, feeds, market_checks, migration,
                       pipeline, public_context, social, jupiter_leads):
            self.enterContext(patch.object(module, "time", clock))
        for module in (weir, weir_quota):
            self.enterContext(patch.object(module, "time", lambda: NOW))
        self.enterContext(patch.dict(os.environ, {
            "ENABLE_WEIR": "true", "WEIR_API_KEY": posts.KEY, "WEIR_DAILY_CREDITS": "50",
            "ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": _TOKEN,
            "PIP_SHRINE_ENABLED": "0",
        }, clear=True))
        self.enterContext(patch.object(tg_stream, "_transport", lambda: httpx.MockTransport(self.reply)))
        self.enterContext(patch.object(weir_quota, "_PATH", folder / "credits.sqlite3"))
        self.enterContext(patch.object(creator, "_DB", folder / "launches.sqlite3"))
        self.enterContext(patch.object(evidence, "OBSERVATIONS", folder / "no-local-data.json"))
        self.enterContext(patch.object(entry_quotes, "_GAP", 0))
        self.history_known = False
        self.calls = []

    def rpc(self, body):
        method = body["method"]
        key, options = body["params"]
        self.assertEqual(options["commitment"], "finalized")
        if method == "getMultipleAccounts":
            accounts = fixture(NOW - 3, quote=USDC)
            value = [accounts[4]] if key == [MINT] else accounts
            result = {"context": {"slot": SLOT}, "value": value}
        elif method == "getSignaturesForAddress":
            self.assertEqual(key, launches.OWNER)
            result = [launches.listing(2), launches.listing(1)] if self.history_known else []
        else:
            self.assertEqual(method, "getTransaction")
            result = {launches.sig(1): launches.event(1, launches.OLD, launch=True, after=20),
                      launches.sig(2): launches.event(2, MINT, launch=True, after=1)}[key]
        return {"jsonrpc": "2.0", "id": body["id"], "result": result}

    def reply(self, request):
        host, path = request.url.host, request.url.path
        self.calls.append((host, path.rsplit("/", 1)[-1]))
        headers = {"date": formatdate(NOW, usegmt=True)}
        if host == "api.dexscreener.com":
            if path.startswith("/token-"):
                data = [{"chainId": "solana", "tokenAddress": MINT}]
            elif path.endswith("/" + launches.OLD):
                data = [launches.market()]
            else:
                self.assertTrue(path.endswith("/" + MINT))
                data = [pool()]
        elif host == "api.geckoterminal.com":
            data = {"data": tape() if path.endswith("/trades") else []}
        elif host == "web3.binance.com":
            panel = ({"tokens": []} if "/unified/" in path else
                     {"leaderBoardList": []} if "/social/" in path else [])
            data = {"code": "000000", "data": panel}
        elif host == "api.kraken.com":
            bars = [[NOW - 300 * i, 100, 108, 95, 100, 100, 25, 50] for i in range(289)]
            data = {"error": [], "result": {"XXBTZUSD": bars, "SOLUSD": bars}}
        elif host == "api.rugcheck.xyz":
            data = (dict(launches.report(launches.OLD), detectedAt=iso(7200))
                    if launches.OLD in path else issuer())
        elif host == "api.mainnet-beta.solana.com":
            data = self.rpc(json.loads(request.content))
        elif host == "api.jup.ag" and path == "/tokens/v2/toptraded/5m":
            self.assertEqual(request.method, "GET")
            self.assertEqual(dict(request.url.params), {"limit":"100"})
            self.assertFalse(set(request.headers) & {"authorization", "cookie", "x-api-key"})
            data = []
        elif host == "api.jup.ag":
            self.assertEqual((request.method, path), ("GET", "/swap/v2/order"))
            self.assertNotIn("taker", request.url.params)
            data = _response(request.url.params, bridge=False)
            data["routePlan"][0]["swapInfo"].update(ammKey=USDC_POOL, label="Pump.fun Amm")
        elif host == "api.telegram.org":
            if path.endswith("/getChat"):
                info = {"username": "TestPublic", "id": _ID, "type": "channel"}
            else:
                self.assertTrue(path.endswith("/getChatMemberCount"))
                info = 500_000
            data = {"ok": True, "result": info}
        elif host == "api.weirapp.io" and path == "/v1/usage":
            data = {"data": posts.BASE, "meta": {"requestId": "usage"}}
        elif host == "api.weirapp.io" and path == "/v1/x/search":
            self.assertEqual(json.loads(request.content)["phrase"], MINT)
            rows = [posts.post(i, i * (27 if i <= 10 else 35)) for i in range(1, 16)]
            for row in rows:
                row["text"] = row["text"].replace(posts.MINT, MINT)
            data = {"data": rows, "meta": {"requestId": "search", "nextCursor": None}}
            headers.update({"x-credits-charged": "16", "x-credits-remaining": "1484"})
        else:
            self.fail("Unexpected HTTP query in the offline path")
        return httpx.Response(200, json=data, headers=headers)

    async def test_nine_to_ten_and_both_vetoes_across_real_workers(self):
        asyncio.get_running_loop().slow_callback_duration = 2
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        account = SimpleNamespace(snapshot=BOOK.copy, voting_snapshot=BOOK.copy, held=lambda: [])
        async with VoterPool(folder, "offline-evidence") as workers:
            self.isolate(folder)
            engine = VotingEngine(workers.voters, timeout=8)
            app = pipeline.Pipeline(folder, account, engine=engine)
            app.workers = workers
            async with feeds.MarketFeeds(httpx.MockTransport(self.reply)) as feed:
                # Only time-separated raw pool totals are supplied. The reader computes
                # the baseline, parses the 20 transactions, and derives the chart.
                for age, volume in [(900, 1000), (600, 1100), (300, 1200)]:
                    prior = feeds._quote(pool() | {"volume": {"m5": volume}}, NOW - age)
                    evidence.record_volume(feed.client, prior, NOW - age)
                await app.live_cycle(feed)
                row, = app.status["scans"]
                self.assertTrue(feed.funded_search)
                self.assertFalse(creator._states[feed.client].long_reads)
                self.assertEqual(app.status["review_summary"]["both_flow_clear"], 1)
                self.assertIn("Jupiter 5m 0 leads", app.status["sources"]["DexScreener"])
                token = Candidate(**read(folder / "signals.json")["candidates"][0])
                self.assertEqual((row["amount"], row["yes"], row["approved"], row["entered"]),
                                 (.42, 10, True, False), row["votes"])
                self.assertEqual({v["agent"] for v in row["votes"] if v["vote"] == "NO"},
                                 {"DEV_WATCHER", "TG_SCANNER"})
                self.assertEqual((token.tg_members, token.tg_at, token.dev_at), (500_000, None, None))
                self.assertEqual((token.x_independent, token.x_velocity_pct), (10, 100.))
                self.assertEqual((token.whale_wallets, token.whale_net_usd, token.flow_wallets), (3, 900, 20))
                self.assertEqual((token.volume_windows, token.volume_median_5m), (3, 1100))
                self.assertEqual(token.mint_check, "verified")
                self.assertIn("unavailable", token.dev_status)
                self.assertTrue(token.migration_verified)
                self.assertEqual((token.entry_quote_raw, token.tokens_quote_raw, token.return_quote_raw),
                                 (420000, MIN_TOKENS, MIN_BACK))
                # A cooldown cannot reuse the prior post sample or a channel's size.
                await app.live_cycle(feed)
                again, = app.status["scans"]
                self.assertFalse(feed.funded_search)  # Approval gives the wallet priority.
                self.assertEqual((again["yes"], again["approved"], again["tg_members"]), (9, False, 500_000))
                self.assertIn("cooling", again["x_status"])
                self.assertEqual({v["agent"] for v in again["votes"] if v["vote"] == "NO"},
                                 {"DEV_WATCHER", "X_SENTIMENT", "TG_SCANNER"})
                self.assertEqual([route for host, route in self.calls if host == "api.weirapp.io"],
                                 ["usage", "search"])
                self.assertEqual([route for host, route in self.calls if host == "api.telegram.org"],
                                 ["getChat", "getChatMemberCount"])
                self.assertEqual([route for host, route in self.calls if host == "api.jup.ag"],
                                 ["5m", "order", "order", "order", "order"])
                self.assertIn("16 free credits", weir_quota.usage_text(50))
                self.assertEqual(app.totals["entries"], 0)

            # Recheck the original evidence if a finalized clean prior launch is
            # later available. Either new risk independently blocks ten approvals.
            self.history_known = True
            async with feeds.MarketFeeds(httpx.MockTransport(self.reply)) as other:
                checked = await creator.observe_launch(other.client, token, issuer())
                self.assertEqual(checked.dev_prior_launches, 1, checked.dev_status)
            for role, bad in [("RUG_GUARD", replace(checked, largest_pct=12, top10_pct=25)),
                              ("MACRO_CHIEF", replace(checked, btc_change_pct=-8))]:
                result, _ = await engine.evaluate(bad, BOOK, NOW)
                self.assertEqual((result.yes, result.vetoes, result.approved, result.faults),
                                 (10, (role,), False, ()))
            statuses = workers.snapshot()
            self.assertEqual(len({info["pid"] for info in statuses.values()}), 12)
            self.assertTrue(all(info["ballots"] == 4 and info["last_pid"] == info["pid"]
                                for info in statuses.values()))
            journal = (folder / "decisions.jsonl").read_text(encoding="utf8")
            for private in (posts.KEY, _TOKEN, "Public observation"):
                self.assertNotIn(private, journal)
