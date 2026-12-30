"""Optional evidence for live Solana candidates. Unknown observations stay None.

GeckoTerminal identifies transaction signers, not beneficial owners. Large
swaps and offsetting flows are signals, not proof of skill or wash trading.
The optional local observations file contains aggregate data, never API keys.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from fractions import Fraction
from pathlib import Path
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import MAX_AGE, Candidate
from data import gecko_window
from data.creator import CreatorWarnings, observe_launch, resolved_creator
from data.flow_continuity import FlowHistory, InconsistentTrades, PAGE
from data.shrine import fallback as shrine_fallback
from data.volume_windows import WINDOW, VolumeWindows, unavailable
from live.tokens import USDC, WSOL

OBSERVATIONS = Path(__file__).with_name("observations.json")
POOL_API = "https://api.geckoterminal.com/api/v2/networks/solana/pools"
LARGE_SWAP_USD = 250.0
_ENRICH_TIMEOUT = 8.5
MAX_RESPONSE = 1_000_000
MAX_SWAPS = PAGE
ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
DECIMAL_AMOUNT = re.compile(r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
SaleEvents = dict[str, tuple[float, Fraction]]


@dataclass
class _State:
    """One state per client. Only recent raw DEX volumes can survive a restart."""
    retry_at: float = 0.0
    sales: dict[tuple[str, str, str], SaleEvents] = field(default_factory=dict)
    flags: dict[tuple[str, str, str], tuple[float, int]] = field(default_factory=dict)
    volumes: VolumeWindows = field(default_factory=VolumeWindows)
    flows: FlowHistory = field(default_factory=FlowHistory)

    def prune(self, now: float) -> None:
        self.flows.prune(now)
        for key, events in list(self.sales.items()):
            kept = {uid: e for uid, e in events.items() if 0 <= now - e[0] <= WINDOW}
            if kept:
                self.sales[key] = kept
            else:
                del self.sales[key]
        self.flags = {k: v for k, v in self.flags.items() if 0 <= now - v[0] <= WINDOW}


_states: WeakKeyDictionary[httpx.AsyncClient, _State] = WeakKeyDictionary()


def attach_windows(client: httpx.AsyncClient, history: VolumeWindows) -> VolumeWindows:
    """Attach once, before collecting the first live scan for this client."""
    if client not in _states:
        _states[client] = _State(volumes=history)
    return _states[client].volumes


def _address(value: object) -> bool:
    return isinstance(value, str) and ADDRESS.fullmatch(value) is not None


def record_volume(client: httpx.AsyncClient, candidate: Candidate, now: float) -> dict:
    """Warm the same-pool baseline from discovery quotes, including unreviewed pools."""
    if not _address(candidate.mint) or not _address(candidate.pair):
        return unavailable("Invalid mint or pool")
    state = _states.get(client)
    if state is None:
        state = _states[client] = _State()
    return state.volumes.observe(candidate, now)


def _unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate observation fields")
    return record


def _invalid_number(value: str):
    raise ValueError(f"Non-finite JSON number {value}")


def _read_observations() -> dict:
    try:
        with OBSERVATIONS.open("rb") as handle:
            raw = handle.read(1_000_001)
        if len(raw) > 1_000_000:
            return {}
        doc = json.loads(raw, object_pairs_hook=_unique)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _recent(table: object, key: str, now: float, ttl: int) -> dict:
    row = table.get(key) if isinstance(table, dict) and _address(key) else None
    stamp = row.get("as_of") if isinstance(row, dict) else None
    if type(stamp) in (float, int) and now - ttl <= stamp <= now:
        return row
    return {}


def _count(n: object) -> bool:
    return type(n) is int and 0 <= n <= 1_000_000_000


def _social(doc: dict, mint: str, now: float) -> tuple[dict, str]:
    row = _recent(doc.get("social"), mint, now, MAX_AGE)
    source = row.get("source")
    current, prior, bots = (row.get(k) for k in ("mentions_5m", "previous_5m", "suspected_bot_5m"))
    if (source not in ("x", "telegram", "x+telegram")
            or not all(_count(x) for x in (current, prior, bots))
            or prior < 5 or current < 5 or bots > current):
        return {}, "Social: no fresh, comparable mention counts"
    return {
        "social_at": row["as_of"],
        "social_mentions": current,
        "social_velocity_pct": 100 * (current - prior) / prior,
        "bot_pct": 100 * bots / current,
    }, f"Social: user-provided {source} aggregates"


def _history(doc: dict, report: dict, creator: str, mint: str, now: float) -> dict:
    """Missing histories and unmarked launches cannot count as a clean record."""
    if not _address(creator):
        return {}
    row = _recent(doc.get("creators"), creator, now, 86400)
    result = {"dev_" + k: row[k] for k in ("rugs", "dumps") if _count(row.get(k))}
    if report.get("mint") != mint or report.get("creator") != creator:
        return result
    tokens = report.get("creatorTokens")
    if not isinstance(tokens, list) or not tokens:
        return result
    # Only use explicit per-mint flags. A missing field supplies no evidence.
    for flag, field in (("rugged", "dev_rugs"), ("dumped", "dev_dumps")):
        flags = {}
        complete = True
        for item in tokens:
            if not isinstance(item, dict) or not _address(item.get("mint")):
                complete = False
                continue
            if item["mint"] == mint:
                continue
            if item.get("creator", creator) != creator or type(item.get(flag)) is not bool:
                complete = False
                continue
            if item["mint"] in flags:
                complete = False
            flags[item["mint"]] = flags.get(item["mint"], False) or item[flag]
        if flags and (complete or any(flags.values())):
            result[field] = max(result.get(field, 0), sum(flags.values()))
    return result


def _retry_after(header: str) -> float:
    """Retry-After may be delta seconds or an HTTP date."""
    try:
        delay = float(header)
    except ValueError:
        try:
            retry = parsedate_to_datetime(header)
            delay = retry.timestamp() - time.time() if retry.tzinfo else 60
        except (TypeError, ValueError, OverflowError, OSError):
            return 60
    return min(delay, 86400) if math.isfinite(delay) and delay >= 1 else 60


def gecko_cooling_down(client: httpx.AsyncClient) -> bool:
    """One provider quota across pool discovery and tape requests on this client."""
    state = _states.get(client)
    return state is not None and state.retry_at > time.monotonic()


def gecko_backoff(client: httpx.AsyncClient, retry_after: str) -> None:
    state = _states.setdefault(client, _State())
    # Concurrent 429 responses can extend an existing delay, never shorten it.
    state.retry_at = max(state.retry_at, time.monotonic() + _retry_after(retry_after))
    if window := gecko_window.budget(client):
        window.throttled()


async def _fetch(client: httpx.AsyncClient, pool: str) -> tuple[list, str]:
    if not _address(pool):
        return [], "no valid pool"
    if gecko_cooling_down(client):
        return [], "HTTP 429 cooldown"
    if window := gecko_window.budget(client):
        if blocked := await window.trade(lambda: gecko_cooling_down(client)):
            return [], blocked
    try:
        url = f"{POOL_API}/{pool}/trades"
        async with asyncio.timeout(6), client.stream("GET", url, timeout=5) as response:
            if response.status_code == 429:
                gecko_backoff(client, response.headers.get("retry-after", ""))
                return [], "HTTP 429"
            if response.status_code != 200:
                return [], f"HTTP {response.status_code}"
            if "content-range" in response.headers:
                return [], "malformed tape"
            if not 0 <= int(response.headers.get("content-length", "0")) <= MAX_RESPONSE:
                return [], "oversized tape"
            buf = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65536):
                if len(buf) + len(chunk) > MAX_RESPONSE:
                    return [], "oversized tape"
                buf.extend(chunk)
            if ("content-length" in response.headers
                    and response.headers.get("content-encoding", "identity").lower() == "identity"
                    and int(response.headers["content-length"]) != len(buf)):
                return [], "malformed tape"
            # Preserve raw decimal amounts up to the exact comparisons in _tape.
            info = json.loads(buf, object_pairs_hook=_unique, parse_float=Decimal,
                              parse_constant=_invalid_number)
            if isinstance(info, dict) and isinstance(info.get("data"), list):
                # The byte cap bounds the response. Resolve duplicate rows and
                # adverse fills before applying the usable trade count limit.
                return info["data"], "ok"
    except httpx.HTTPStatusError as exc:
        return [], f"HTTP {exc.response.status_code}"
    except (ValueError, InvalidOperation, RecursionError, httpx.DecodingError):
        return [], "malformed tape"
    except (httpx.HTTPError, TimeoutError):
        return [], "unavailable"
    return [], "malformed tape"


@dataclass
class _PendingTape:
    """A one-use read bound to this inspection's original live pool quote."""
    client: httpx.AsyncClient
    quote: Candidate
    task: asyncio.Task[tuple[list, str]] | None

    def take(self, client: httpx.AsyncClient, c: Candidate, pool: str):
        original = self.quote
        if (self.task is None or client is not self.client or original.mint != c.mint
                or original.pair != pool or original.quote_mint != c.quote_mint
                or original.observed_at != c.observed_at):
            raise ValueError("Tape read does not match this pool quote")
        task, self.task = self.task, None
        return task


@asynccontextmanager
async def prefetch_tape(client: httpx.AsyncClient, c: Candidate):
    """Overlap the raw read with RugCheck, leaving all interpretation to enrich."""
    if c.source != "live" or not _address(c.mint) or not _address(c.pair):
        yield None
        return
    async def read():
        rows, status = await _fetch(client, c.pair)
        if not rows and status in ("HTTP 429", gecko_window.COOLING, gecko_window.LIMITED):
            # Start listening during the outstanding audit. Only enrich()
            # may consume or interpret the exact audited market's data.
            from data.shrine import warm_fallback
            warm_fallback(client, c)
        return rows, status

    task = asyncio.create_task(read())
    pending = _PendingTape(client, c, task)
    try:
        yield pending
    finally:
        pending.task = None
        if not task.done():
            task.cancel()
        # Drain an abandoned read even if the audit failed or was cancelled.
        await asyncio.gather(task, return_exceptions=True)


def _positive(value: object) -> float | None:
    if not isinstance(value, (str, int, float, Decimal)) or isinstance(value, bool):
        return None
    if isinstance(value, str) and not DECIMAL_AMOUNT.fullmatch(value):
        return None
    try:
        n = float(value)
    except (ValueError, OverflowError):
        return None
    if n == 1e12 and Decimal(str(value)) > 10**12:
        return None
    return n if math.isfinite(n) and 0 < n <= 1e12 else None


def _same_fill(a: dict, b: dict, buy: bool) -> bool:
    """Compare the executed legs, allowing confirmation updates and equivalent decimal text."""
    for name in ("tx_hash", "tx_from_address", "from_token_address", "to_token_address", "kind"):
        if (name in a) != (name in b) or a.get(name) != b.get(name):
            return False
    price = "price_to_in_usd" if buy else "price_from_in_usd"
    for name in ("from_token_amount", "to_token_amount", "volume_in_usd", price):
        x, y = a.get(name), b.get(name)
        if type(x) is type(y) and x == y and (not isinstance(x, Decimal) or str(x) == str(y)):
            continue
        # In Python True equals 1, but it cannot be used as a trade amount.
        if (not _positive(x) or not _positive(y) or max(len(str(x)), len(str(y))) > 512
                or Decimal(str(x)) != Decimal(str(y))):
            return False
    return True


def _trades(rows: list, pool: str, source: str, *, mint: str, quote: str, now: float):
    """Deduplicate fills, excluding conflicting event IDs or transaction signers."""
    events, owners = {}, {}
    buy_txs, precise = set(), True
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("attributes"), dict):
            continue
        uid, t = row.get("id"), row["attributes"]
        if not isinstance(uid, str) or not 0 < len(uid) <= 256:
            continue
        tx, wallet = t.get("tx_hash"), t.get("tx_from_address")
        if not isinstance(tx, str) or not 0 < len(tx) <= 128 or not _address(wallet):
            continue
        # Gecko supplies its anomaly flag. Shrine has no such flag and
        # independently checks the execution against that pool's WSOL mark.
        if (row.get("type", "trade") != "trade"
                or t.get("is_anomalous", source != "Shrine") is not False
                or t.get("pool_address", pool) != pool
                or t.get("success", True) is not True or t.get("failed", False) is not False
                or t.get("err") is not None or t.get("error") is not None
                or t.get("status", "success") not in ("success", "confirmed", "finalized")):
            continue
        # A stale row or another market must not mask a current offsetting fill.
        try:
            date = datetime.fromisoformat(t["block_timestamp"])
            if date.tzinfo is None:
                continue
            when = date.timestamp()
        except (ValueError, TypeError, KeyError, OSError, OverflowError):
            continue
        if not 0 <= now - when <= WINDOW:
            continue
        buy = t.get("to_token_address") == mint
        if buy == (t.get("from_token_address") == mint):
            continue
        counter = t.get("from_token_address" if buy else "to_token_address")
        if quote and _address(counter) and counter != quote:
            continue
        # Identical attributes can still be labelled as two different pools
        # by their envelopes. Never resolve that ambiguity by arrival order.
        if row.get("pool_address", pool) != pool:
            events[uid] = None
            continue
        # Even an incomplete or disputed buy prevents a sibling sale from
        # establishing standalone exit evidence. It never adds positive flow.
        if buy or t.get("kind") == "buy":
            buy_txs.add(tx)
        if not _address(counter):
            continue
        # A duplicate must not hide an executed but unpriced offsetting sale.
        # This check survives rejection of the disputed event or transaction.
        raw = t.get("volume_in_usd")
        usd = _positive(raw)
        if (quote and (usd is None or len(str(raw)) > 512)
                and t.get("kind") == ("buy" if buy else "sell") and _executed(t)):
            precise = False
        # Even a repeated event ID can reveal a disputed transaction signer.
        if owners.setdefault(tx, wallet) != wallet:
            owners[tx] = None
        if uid not in events:
            events[uid] = (t, date, buy, usd)
            continue
        previous = events[uid]
        if previous and (previous[1:3] != (date, buy) or not _same_fill(previous[0], t, buy)):
            events[uid] = None
    accepted = []
    for uid, fill in events.items():
        if fill is None:
            continue
        t, date, buy, usd = fill
        if owners[t["tx_hash"]] is not None:
            accepted.append((uid, t, date.timestamp(), buy, usd))
    return accepted, buy_txs, precise


def _executed(t: dict) -> bool:
    """Require a parseable Solana transaction ID, signer and two positive legs.

    These are provider-reported trades. They do not prove an arbitrary wallet
    can exit, or that different transaction signers have different owners.
    """
    if (t.get("kind") not in ("buy", "sell") or not _positive(t.get("from_token_amount"))
            or not _positive(t.get("to_token_amount"))):
        return False
    try:
        tx, signer = t["tx_hash"], t["tx_from_address"]
        return (str(Signature.from_string(tx)) == tx and tx != "1" * 64
                and str(Pubkey.from_string(signer)) == signer and signer != "1" * 32)
    except ValueError:
        return False


def _flow_number(value: Fraction | int) -> float:
    """Keep the side of an integer vote boundary when exporting a JSON float."""
    result = float(value)
    if result.is_integer() and value != result:
        return math.nextafter(result, math.inf if value > result else -math.inf)
    return result


def _tape(rows: list, mint: str, creator: str, watch: set, now: float,
          sales: SaleEvents | None = None, *, pool: str = "", quote: str = "",
          source: str = "GeckoTerminal", alias: str = "",
          alias_sales: SaleEvents | None = None, continuity: FlowHistory | None = None,
          market: Candidate | None = None) -> tuple[dict, str]:
    # Count USD on each side per signer, including all their small fills when
    # a large swap or an explicit watchlist entry qualifies that signer.
    flows = defaultdict(lambda: [0, 0])
    closes: dict[int, tuple[float, float]] = {}
    seen, large, transactions = set(), set(), set()
    sellers = []
    known_creator = _address(creator)
    if sales is None:
        sales = {}
    latest = 0.0
    fills, buy_txs, precise = _trades(rows, pool, source, mint=mint, quote=quote, now=now)
    for uid, t, when, buy, usd in fills:
        wallet, tx = t["tx_from_address"], t["tx_hash"]
        if "kind" in t and t["kind"] != ("buy" if buy else "sell"):
            continue
        if usd is None:
            continue
        # Keep every sub-cent fill, including offsetting sells, until after
        # net and percentage calculations. Never turn a malformed amount
        # into a positive signal by dropping just one side of a wallet.
        raw = str(t["volume_in_usd"])
        try:
            amount = Fraction(raw) if len(raw) <= 512 else None
        except (ValueError, OverflowError, ZeroDivisionError):
            amount = None
        if not buy and (wallet == creator or (alias_sales is not None and wallet == alias)):
            # Retain incomplete adverse observations even when the exact
            # amount is too long to score. Keep supported split sales exact.
            target = sales if wallet == creator else alias_sales
            target.setdefault(uid, (when, amount if amount is not None else Fraction(str(usd))))
        if quote and not _executed(t):
            continue
        if amount is None:
            precise = False
            continue
        seen.add(uid)
        transactions.add(tx)
        latest = max(when, latest)
        flows[wallet][0 if buy else 1] += amount
        if amount >= LARGE_SWAP_USD or wallet in watch:
            large.add(wallet)
        if (not buy and known_creator and wallet not in (creator, alias)
                and now - when <= MAX_AGE and pool and quote):
            sellers.append((tx, wallet, when))
        price = _positive(t.get("price_to_in_usd" if buy else "price_from_in_usd"))
        bucket = int(when // 30)
        if price and bucket < int(now // 30) and (bucket not in closes or when > closes[bucket][0]):
            closes[bucket] = (when, price)
    result = {}
    # Count a single adverse five-minute window, including split sales.
    # Retain this signal even if the last swap is too old for a positive vote.
    if sum(usd for _, usd in sales.values()) >= LARGE_SWAP_USD:
        result["dev_dumps"] = 1
    earlier = ()
    if continuity is not None and market is not None:
        # No aggregate ever crosses a scan. Extend a *current*, saturated
        # primary sample only when every row passed the normal checks.
        # Freshness, independent sales and chart bars stay current-page only.
        if (source == "GeckoTerminal" and pool and quote and precise
                and len(seen) == len(rows) == MAX_SWAPS
                and len(transactions) >= 5 and 0 <= now - latest <= MAX_AGE):
            identity = (mint, quote, market.dex_id, creator, alias)
            try:
                earlier = continuity.earlier(pool, identity, now, market.observed_at, fills)
            except InconsistentTrades:
                return result, "conflicting trade identity across overlapping samples"
        else:
            continuity.discard(market.pair)
    if not precise:
        return result, "invalid or unsupported trade amount"
    if len(seen) > MAX_SWAPS:
        return result, "too many distinct swaps in sample"
    if not seen or now - latest > MAX_AGE:
        return result, "no fresh swaps"
    if len(transactions) >= 5:
        for trade in earlier:
            flows[trade.wallet][0 if trade.buy else 1] += trade.amount
            if trade.amount >= LARGE_SWAP_USD or trade.wallet in watch:
                large.add(trade.wallet)
        # The launch signer and reported fee address cannot demonstrate
        # outside accumulation, even if tracked. Keep each one's negative
        # net, all creator warnings and both sides of turnover and churn.
        related = {creator, alias} if pool and quote else set()
        net = []
        for wallet in sorted(large):
            buys, sells = flows[wallet]
            balance = buys - sells
            net.append(min(0, balance) if wallet in related else balance)
        positive = [flow for flow in net if flow > 0]
        result["whale_net_usd"] = _flow_number(sum(net))
        result["whale_wallets"] = len(positive)
        if pool and quote:
            if positive:
                result["whale_dominance_pct"] = _flow_number(100 * max(positive) / sum(positive))
            result["flow_wallets"] = len(flows)
            result["flow_at"] = latest
            # Exclude every sale sharing a transaction with a buy before taking
            # a timestamp. The newest trade of either kind remains flow_at.
            standalone = [(w, at) for tx, w, at in sellers if tx not in buy_txs]
            result["seller_wallets"] = len({w for w, _ in standalone})
            result["sale_at"] = max((at for _, at in standalone), default=None)
        buys = sum(b for b, _ in flows.values())
        gross = buys + sum(s for _, s in flows.values())
        result["buy_share_pct"] = _flow_number(100 * buys / gross)
        # Both sides of each matched same-wallet dollar count as churn.
        matched = sum(2 * min(b, s) for b, s in flows.values())
        result["wash_pct"] = _flow_number(100 * matched / gross)
    # Require completed contiguous bars; don't forward-fill missing trades.
    end = int(now // 30) - 1
    recent = []
    while end in closes:
        recent.append(closes[end][1])
        end -= 1
    if len(recent) >= 3:
        result["closes"] = tuple(reversed(recent))
    total = len(seen) + len(earlier)
    extra = f", {len(earlier)} earlier fills from overlapping samples" if earlier else ""
    return result, (f"{total} swaps in 5m sample, {len(flows)} signers, "
                    f"{total - len(flows)} repeat swaps, {len(large & watch)} tracked signers{extra}")


def _sale_expiry(sales: SaleEvents) -> float:
    """First instant after which a five-minute total drops below the warning level."""
    if sum(usd for _, usd in sales.values()) < LARGE_SWAP_USD:
        return 0
    newest = sorted(sales.values(), reverse=True)
    low, high = 1, len(newest)
    while low < high:
        mid = (low + high) // 2
        if sum(usd for _, usd in newest[:mid]) >= LARGE_SWAP_USD:
            high = mid
        else:
            low = mid + 1
    return newest[low - 1][0] + WINDOW


async def enrich(
    client: httpx.AsyncClient, candidate: Candidate, rug_report: dict | None,
    pool: str | None = None, pending: _PendingTape | None = None,
) -> Candidate:
    """Join observations by exact Solana mint, pool and deployer."""
    if candidate.source != "live" or not _address(candidate.mint):
        return candidate
    started = time.monotonic()
    report = rug_report if isinstance(rug_report, dict) else {}
    creator = candidate.creator
    if not creator and report.get("mint") == candidate.mint and _address(report.get("creator")):
        creator = report["creator"]
    exact_pool = candidate.pair if pool is None or pool == candidate.pair else ""
    tape_read = (pending.take(client, candidate, exact_pool) if pending is not None
                 else asyncio.ensure_future(_fetch(client, exact_pool)))
    local_read = asyncio.create_task(asyncio.to_thread(_read_observations))
    completed_local = {}
    timed_out = False
    try:
        async with asyncio.timeout(7):
            doc, (rows, status) = await asyncio.gather(local_read, tape_read)
    except TimeoutError:
        timed_out = True
        doc, rows, status = {}, [], "timeout"
        # A stalled market read must not erase a completed local warning.
        # Never wait longer for the file or infer a clean record on timeout.
        if local_read.done() and not local_read.cancelled() and local_read.exception() is None:
            completed_local = local_read.result()
        if tape_read.done() and not tape_read.cancelled() and tape_read.exception() is None:
            rows, _ = tape_read.result()
    finally:
        # gather propagates a child exception before its sibling has finished.
        unfinished = [task for task in (local_read, tape_read) if not task.done()]
        if unfinished:
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)
    source = "GeckoTerminal"
    # Never fill in a sparse, empty-but-valid or structurally invalid Gecko
    # sample with another provider. Each ballot uses one source only.
    if (not timed_out and not rows and exact_pool
            and (status.startswith(("HTTP 429", "HTTP 5"))
                 or status in ("unavailable", "timeout", gecko_window.LIMITED))):
        budget = min(2.7, 7.0 - (time.monotonic() - started))
        backup = await shrine_fallback(client, candidate, budget)
        if backup:
            rows, source = backup, "Shrine"
    # Only an already verified launch may affect this inspection. Keep
    # the provider's fee address as an additional exclusion and warning
    # source. A lookup triggered below cannot rewrite an existing ballot.
    signer = resolved_creator(client, candidate, report)
    # A retry may already carry the signer. The bound report still names
    # the original recipient, whose trades and adverse flags must survive.
    original = (report["creator"] if signer and report.get("mint") == candidate.mint
                and _address(report.get("creator")) else creator)
    creator = signer or original
    alias = original if original and original != creator else ""
    now = time.time()
    state = _states.setdefault(client, _State())
    state.prune(now)
    volume = record_volume(client, candidate, now) if exact_pool else unavailable("Pool mismatch")
    wallets = doc.get("smart_wallets")
    watch = {w for w in wallets if _address(w)} if isinstance(wallets, list) else set()
    social, social_note = _social(doc, candidate.mint, now)
    history = {}
    recalled = False
    owners = (creator, alias) if alias else (creator,)
    for identity in owners:
        flags = _history(doc, report, identity, candidate.mint, now)
        if completed_local:
            for name, count in _history(completed_local, {}, identity, candidate.mint, now).items():
                if count:
                    flags[name] = max(count, flags.get(name, 0))
        # Keep warnings scoped to their original identity. A clean fee
        # account says nothing about the signer's previous launches.
        for name in ("dev_dumps", "dev_rugs"):
            prior = getattr(candidate, name)
            if identity == original and _count(prior) and prior > 0:
                flags[name] = max(prior, flags.get(name, 0))
            key = (candidate.mint, identity, name)
            if flags.get(name, 0) > 0:
                state.flags[key] = now, flags[name]
            elif key in state.flags:
                flags[name] = state.flags[key][1]
                recalled = True
            if name in flags and (identity == creator or flags[name] > 0):
                history[name] = max(history.get(name, 0), flags[name])
    # An identical sale can have a different provider ID. Keep separate
    # totals and retain an adverse threshold across a source switch.
    current = {identity: state.sales.get((candidate.mint, identity, source), {})
               for identity in owners}
    sales = current[creator]
    stale = (timed_out or type(candidate.observed_at) not in (int, float)
             or not now - MAX_AGE <= candidate.observed_at <= now)
    continuity = state.flows
    if (stale or status != "ok" or not exact_pool or candidate.quote_mint not in (WSOL, USDC)
            or len({candidate.pair, candidate.mint, candidate.quote_mint}) != 3
            or candidate.dex_id not in ("pumpswap", "raydium")):
        if _address(candidate.pair):
            continuity.discard(candidate.pair)
        continuity = None
    tape, detail = _tape(rows, candidate.mint, creator, watch, now, sales,
                         pool=exact_pool, quote=candidate.quote_mint, source=source,
                         alias=alias, alias_sales=current.get(alias) if alias else None,
                         continuity=continuity, market=candidate)
    if stale:
        tape = {k: v for k, v in tape.items() if k == "dev_dumps"}
        detail = "stale or invalid pool quote"
    for identity, events in current.items():
        if events:
            state.sales[(candidate.mint, identity, source)] = events
    other = "GeckoTerminal" if source == "Shrine" else "Shrine"
    # Never combine partial sales across identities or providers.
    sale_until = max(_sale_expiry(state.sales.get((candidate.mint, identity, provider), {}))
                     for identity in owners for provider in (source, other))
    if sale_until:
        tape["dev_dumps"] = 1
    current_sale = "dev_dumps" in tape
    if current_sale:
        history["dev_dumps"] = max(history.get("dev_dumps", 0), tape.pop("dev_dumps"))
        creator_note = "Creator: at least $250 sold in 5m (dump proxy)"
    elif recalled:
        creator_note = "Creator: prior adverse flag retained for 5m"
    elif len(history) == 2:
        creator_note = "Creator: prior launch data supplied"
    else:
        creator_note = "Creator: incomplete history"
    tape_note = "GeckoTerminal: " + (detail if status == "ok" else status)
    if source == "Shrine":
        tape_note += f" / Shrine: {detail} (WSOL converted at observed SOL/USD)"
    # A retry, outage or sparse sample must not reuse earlier positive observations.
    for name in ("whale_net_usd", "whale_wallets", "whale_dominance_pct", "flow_at",
                 "flow_wallets", "seller_wallets", "sale_at", "wash_pct", "buy_share_pct"):
        tape.setdefault(name, None)
    # Coverage counts refer to this inspection. An earlier backup response
    # must not label a successful primary retry as a second fallback.
    prior_notes = tuple(note for note in candidate.notes
                        if not (isinstance(note, str) and note.startswith("GeckoTerminal: ")))
    output = replace(candidate, creator=creator, **tape, **volume, **history, **social,
                     notes=(*prior_notes, tape_note, creator_note, social_note))
    warnings = CreatorWarnings()
    try:
        # Preserve live tape, adverse flags and aggregate observations even
        # when the optional prior-launch review misses its remaining deadline.
        async with asyncio.timeout(max(0, _ENRICH_TIMEOUT - (time.monotonic() - started))):
            return await observe_launch(client, output, report, current_sale=current_sale,
                                        sale_until=sale_until, warnings=warnings)
    except TimeoutError:
        return warnings.incomplete(output, "Creator check timed out before verification")
    except (OSError, TypeError, ValueError, OverflowError, KeyError):
        return warnings.incomplete(output, "Creator check unavailable")
