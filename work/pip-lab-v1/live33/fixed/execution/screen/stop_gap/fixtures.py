"""In-memory public test data only. Supply to httpx.MockTransport in an isolated runner."""
import json
import time
from dataclasses import replace
from email.utils import formatdate

import httpx
from data.entry_quotes import clear_quote
from data.feeds import RUG
from data.market_checks import PRICE, SOLANA, USDC, WSOL
from data.migration import _pump_pool
from data.mock import strong
from solders.pubkey import Pubkey
from tests.test_feeds import report
from tests.test_migration import KEYS, MINT, SLOT, TOKEN_PROGRAM, USDC_POOL, fixture
from tests.test_routes import address


def candidate(now):
    """Every primary result must come from its fixture during this run."""
    token = strong(now, source="live", mint=MINT, pair=USDC_POOL, dex_id="pumpswap",
                   quote_mint=USDC, ticket=.50, price=1., liquidity_usd=40000,
                   creator="", dev_at=None, dev_rugs=None, dev_dumps=None, dev_status="",
                   dev_prior_launches=None, flow_at=None, sale_at=None, flow_wallets=None,
                   seller_wallets=None, whale_net_usd=None, whale_wallets=None,
                   whale_dominance_pct=None, buy_share_pct=None, wash_pct=None,
                   volume_median_5m=None, volume_windows=None, volume_status="",
                   audit_at=None, mint_disabled=None, freeze_disabled=None, contract_safe=None,
                   largest_pct=None, top10_pct=None, lp_locked_pct=None,
                   token_program="", mint_check="", mint_decimals=None,
                   migration_verified=None, migration_at=None, migration_source="",
                   migration_mint="", migration_pool="", migration_status="")
    return clear_quote(token, "")


def _extras():
    quote = Pubkey.from_string(USDC)
    return {mint: str(_pump_pool(Pubkey.from_string(mint), quote)[1])
            for mint in (address(180), address(182))}


def candidates(now):
    token = candidate(now)
    return [token, *(replace(token, mint=mint, pair=pool) for mint, pool in _extras().items())]


def risk_fixture(mint=MINT, pool=USDC_POOL):
    # Use the existing report structure, rebinding the single pool and its LP exclusion.
    example = report()
    data = {k: example[k] for k in ("tokenProgram", "score_normalised", "token",
                                     "risks", "rugged", "markets", "topHolders")}
    data.update(mint=mint, creator=address(178))
    if mint == address(180):
        data["score_normalised"] = 36
    assert data["tokenProgram"] == TOKEN_PROGRAM
    market, = data["markets"]
    market.update(mintA=mint, mintB=USDC, pubkey=pool)
    market["liquidityAAccount"].update(owner=pool, mint=mint)
    data["topHolders"][0]["owner"] = pool
    data["token"]["supply"] = 1000  # test_migration.fixture uses the same synthetic supply
    return data


class Fixture:
    """Four public fixture paths. Every other request is a test failure."""
    def __init__(self, edit=None, now=None, batch=False):
        self.calls = []
        self.groups = {}
        self.edit = edit
        self.now = now
        self.markets = {MINT: USDC_POOL}
        if batch:
            self.markets.update(_extras())

    def _group(self, label, keys):
        assert keys and list(keys) == [mint for mint in self.markets if mint in keys]
        group = ["ABC"[list(self.markets).index(mint)] for mint in keys]
        assert label not in self.groups and all(group == other for other in self.groups.values())
        self.groups[label] = group

    def __call__(self, request):
        now = time.time() if self.now is None else self.now
        status = 200
        url = request.url
        reports = {f"{RUG}/{mint}/report": mint for mint in self.markets}
        if request.method == "GET" and str(url) in reports:
            mint = reports[str(url)]
            label, data = "rug", risk_fixture(mint, self.markets[mint])
        elif request.method == "GET" and str(url.copy_with(query=None)) == PRICE:
            ids = url.params["ids"].split(",")
            assert ids[:2] == [WSOL, USDC]
            assert list(url.params.multi_items()) == [("ids", ",".join(ids))]
            label = "price"
            self._group(label, ids[2:])
            data = {mint: {"usdPrice": 1.0, "blockId": SLOT} for mint in ids}
        elif request.method == "POST" and str(url).rstrip("/") == SOLANA.rstrip("/"):
            query = json.loads(request.content)
            assert query["method"] == "getMultipleAccounts" and query["jsonrpc"] == "2.0"
            keys, options = query["params"]
            assert options == {"commitment": "finalized", "encoding": "base64"}
            accounts = fixture(int(now) - 1, program=TOKEN_PROGRAM, quote=USDC)
            if all(mint in self.markets for mint in keys):
                label = "mint"
                self._group(label, keys)
                values = [None if mint == address(182) else dict(accounts[4]) for mint in keys]
            else:
                assert len(keys) == len(set(keys)) == len(accounts) == 8
                assert keys[:5] == [KEYS[0], KEYS[1], USDC_POOL, KEYS[3], MINT]
                label, values = "migration", accounts
            data = dict(id=query["id"], jsonrpc="2.0", result=dict(context=dict(slot=SLOT), value=values))
        else:
            raise AssertionError("unexpected request outside the four public test fixtures")
        self.calls.append(label)
        if self.edit is not None:
            changed = self.edit(label, data)
            if type(changed) is int:
                status = changed
            elif isinstance(changed, dict):
                data = changed
        return httpx.Response(status, json=data, headers={"date": formatdate(now, usegmt=True), "age": "0"})


def responder(request):
    return Fixture()(request)
