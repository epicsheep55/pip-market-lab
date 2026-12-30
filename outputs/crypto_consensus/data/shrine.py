"""Read-only PumpSwap fallback for a temporarily unavailable GeckoTerminal tape.

One documented Socket.IO data connection (Engine.IO v4 HTTP long polling)
uses at most 7 subscriptions. No credentials, account, historical replay,
transaction building, raw exports or separate dependencies. See
https://shrine.trade/pump/data-api/overview/ and https://shrine.trade/api/terms/
https://socket.io/docs/v4/engine-io-protocol/ and /socket-io-protocol/.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections import OrderedDict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, localcontext
from email.utils import parsedate_to_datetime
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import MAX_AGE, Candidate
from data.volume_windows import WINDOW

URL = "https://sol.shrine.trade/socket.io/"
WSOL = "So11111111111111111111111111111111111111112"
SOL = "subscribe_sol_price"
PRICE = "subscribe"
TRADES = "subscribe_trades"
MAX_POOLS = 3
MAX_BYTES = 512_000
IDLE_SECONDS = 75
MAX_ROWS = 300


def _enabled() -> bool:
    return os.getenv("PIP_SHRINE_ENABLED", "1").strip() == "1"


def _number(v) -> bool:
    if type(v) is Decimal:
        return (v.is_finite() and -323 <= v.adjusted() <= 12
                and len(str(v)) <= 80 and 0 < v <= 10**12)
    return type(v) in (int, float) and 0 < v <= 1e12


def _address(v) -> bool:
    try:
        return (isinstance(v, str) and 32 <= len(v) <= 44 and v != "1" * 32
                and str(Pubkey.from_string(v)) == v)
    except ValueError:
        return False


def _eligible(c: Candidate) -> bool:
    return (c.source == "live" and c.dex_id == "pumpswap" and c.quote_mint == WSOL
            and _address(c.mint) and _address(c.pair) and len({c.pair, c.mint, WSOL}) == 3
            and _number(c.observed_at) and 0 <= time.time() - c.observed_at <= MAX_AGE)


def _unique(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError("duplicate fields")
    return obj


def _read(s):
    try:
        return json.loads(s, object_pairs_hook=_unique, parse_float=Decimal)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc


def _units(value):
    """Preserve exact wire decimals through the shared wallet calculator."""
    if type(value) is Decimal:
        return int(value) if value == int(value) else str(value)
    return value


def _usd(quote, base, mark, rate):
    # All four inputs have passed the 80-character scalar limit. Keep the
    # pool price comparison and USD volume exact, including sub-cent sales.
    # Only the indicative per-token price can require a repeating decimal.
    with localcontext(prec=166):
        paid, units = Decimal(str(quote)), Decimal(str(base))
        expected = units * Decimal(str(mark))
        if not 8 * expected <= 10 * paid <= 12 * expected:
            return None
        volume = paid * Decimal(str(rate))
        return _units(volume), _units(volume / units)


class _Pause(Exception):
    def __init__(self, delay=60.0):
        self.delay = max(60.0, delay)


def _retry(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, OSError, OverflowError, TypeError):
            return 60.0
    return seconds if math.isfinite(seconds) else 60.0


class _Socket:
    def __init__(self, client):
        self.client = client
        self.params = {"EIO": "4", "transport": "polling"}

    async def exchange(self, body=None, timeout=4):
        # No caller cookies, headers, API keys, redirects or client authentication.
        headers = {"Accept-Encoding": "identity"}
        if body is not None:
            headers["Content-Type"] = "text/plain;charset=UTF-8"
        request = httpx.Request("GET" if body is None else "POST", URL,
                                params=self.params, headers=headers, content=body,
                                extensions={"timeout": httpx.Timeout(timeout).as_dict()})
        async with asyncio.timeout(timeout):
            response = await self.client.send(request, stream=True, auth=None, follow_redirects=False)
            try:
                if response.status_code != 200:
                    if response.status_code in (401, 402, 403, 451):
                        raise _Pause(math.inf)
                    raise _Pause(_retry(response.headers.get("retry-after", "")))
                if (response.headers.get("content-encoding", "identity").lower() != "identity"
                        or not 0 <= int(response.headers.get("content-length", "0")) <= MAX_BYTES):
                    raise ValueError("unsupported response")
                data = bytearray()
                async for chunk in response.aiter_bytes(16384):
                    if len(data) + len(chunk) > MAX_BYTES:
                        raise ValueError("response too large")
                    data.extend(chunk)
            finally:
                await response.aclose()
        text = data.decode("utf-8")
        if body is not None and text != "ok":
            raise ValueError("send failed")
        return text

    async def connect(self):
        packet = await self.exchange()
        if not packet.startswith("0"):
            raise ValueError("no Engine.IO handshake")
        sid = _read(packet[1:]).get("sid")
        if not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sid):
            raise ValueError("invalid session")
        self.params["sid"] = sid
        await self.exchange("40")
        if not (await self.exchange()).startswith("40{"):
            raise ValueError("no Socket.IO connection")

    async def close(self):
        if "sid" in self.params:
            try:
                await self.exchange("41\x1e1", timeout=1)
            except (TimeoutError, httpx.HTTPError, ValueError):
                pass


def _trade(row, mint):
    """Only successful, well-formed public trades on the requested base mint."""
    signature = row.get("signature")
    if (row.get("mint") != mint or row.get("protocol") != "PUMPSWAP"
            or row.get("quote", WSOL) != WSOL
            or type(row.get("is_buy")) is not bool or not _address(row.get("wallet"))
            or row.get("success", True) is not True or row.get("failed", False) is not False
            or row.get("is_anomalous", False) is not False or row.get("err") is not None
            or row.get("error") is not None or row.get("status", "success") != "success"
            or not _number(row.get("quote_amount")) or not _number(row.get("token_amount"))
            or not isinstance(signature, str) or not 64 <= len(signature) <= 88):
        return False
    try:
        return signature != "1" * 64 and str(Signature.from_string(signature)) == signature
    except ValueError:
        return False


class _Pool:
    def __init__(self, mint, not_before=0.):
        self.mint = mint
        self.not_before = not_before
        self.quotes = {}
        self.trades = OrderedDict()
        self.disputed = OrderedDict()

    def append(self, data):
        """Reserve the bounded window for different transactions, in arrival order."""
        tx = data["signature"]
        now = time.time()
        while self.disputed and next(iter(self.disputed.values())) < now:
            self.disputed.popitem(last=False)
        if tx in self.disputed:
            return
        row = {k: data[k] for k in ("pool", "signature", "wallet", "timestamp",
                                     "quote_amount", "token_amount", "is_buy")}
        if tx in self.trades:
            # An exact replay must neither evict a seller nor renew the row.
            # Multi-leg or conflicting data invalidates the whole signature.
            if self.trades[tx] != row:
                self.trades[tx] = None
                # Keep a conflict excluded across eviction of ordinary
                # trades. Excess conflicts invalidate a noisy stream.
                if len(self.disputed) >= MAX_ROWS:
                    raise ValueError("too many conflicting trade records")
                self.disputed[tx] = now + WINDOW
            return
        if len(self.trades) >= MAX_ROWS:
            self.trades.popitem(last=False)
        self.trades[tx] = row

    def rows(self, sol, now):
        # The trade message has no quote mint or USD. Check this exact pool's
        # independent WSOL price stream close to the swap and a real SOL/USD
        # observation at or before it. Never substitute today's SOL price.
        rows = []
        for t in self.trades.values():
            if t is None:
                continue
            at = t["timestamp"]
            if not 0 <= now - at <= WINDOW:
                continue
            rate = next((sol[s] for s in range(at, at - 31, -1) if s in sol), None)
            mark = next((self.quotes[s] for s in (at, at - 1, at + 1, at - 2, at + 2)
                         if s in self.quotes), None)
            quote, base = t["quote_amount"], t["token_amount"]
            if not rate or not mark or not (values := _usd(quote, base, mark, rate)):
                continue
            volume, price = values
            buy = t["is_buy"]
            rows.append({"type": "trade", "id": t["signature"], "attributes": {
                "pool_address": t["pool"], "tx_hash": t["signature"], "tx_from_address": t["wallet"],
                "block_timestamp": datetime.fromtimestamp(at, UTC).isoformat(),
                "from_token_address": WSOL if buy else self.mint,
                "to_token_address": self.mint if buy else WSOL,
                "from_token_amount": _units(quote if buy else base),
                "to_token_amount": _units(base if buy else quote),
                "kind": "buy" if buy else "sell", "volume_in_usd": volume,
                "price_to_in_usd" if buy else "price_from_in_usd": price,
            }})
        return rows


class _Feed:
    def __init__(self):
        self.wanted = {}
        self.epochs = {}
        self.task = None
        self.changed = asyncio.Event()
        self.wake = asyncio.Event()
        self.restarted = False
        self.until = self.resume = self.failures = 0
        self.status = "standby"
        self.reset()

    def reset(self):
        self.pools = {}
        self.retired = set()
        self.sol = {}
        self.pending = {}
        self.approved = set()
        self.seq = 0

    def notify(self):
        self.changed.set()
        self.changed = asyncio.Event()

    def subscribe(self, topic, pool=""):
        self.seq += 1
        self.pending[self.seq] = (topic, pool)
        args = [topic, {"pool": pool}] if pool else [topic]
        return f"42{self.seq}" + json.dumps(args, separators=(",", ":"))

    def retire(self):
        # Immediately invalidate removed pools, even if the same pair is
        # re-added before the writer can send its unsubscribe packet.
        for pool, history in list(self.pools.items()):
            if self.wanted.get(pool) != history.mint:
                for topic in (PRICE, TRADES):
                    self.approved.discard((topic, pool))
                self.pending = {i: t for i, t in self.pending.items() if t[1] != pool}
                del self.pools[pool]
                self.retired.add(pool)

    def stage(self, wanted):
        if wanted == self.wanted:
            return
        self.epochs = {pair: self.epochs[pair] if self.wanted.get(pair) == mint and pair in self.epochs
                       else object() for pair, mint in wanted.items()}
        self.wanted = wanted
        self.retire()
        self.wake.set()
        self.notify()

    async def sync(self, socket):
        # Only the run loop writes. Release old slots before adding new ones.
        self.wake.clear()
        self.retire()
        first = not self.seq and not self.restarted
        packets = [] if self.seq else [self.subscribe(SOL)]
        for pool in sorted(self.retired):
            for topic in (PRICE, TRADES):
                packets.append("42" + json.dumps(["un" + topic, {"pool": pool}]))
        self.retired.clear()
        for pool, mint in self.wanted.items():
            if pool not in self.pools:
                self.pools[pool] = _Pool(mint, 0. if first else time.time())
                packets.extend([self.subscribe(PRICE, pool), self.subscribe(TRADES, pool)])
        if packets:
            await socket.exchange("\x1e".join(packets))

    def accept(self, packet):
        if packet.startswith("43"):
            ack = re.fullmatch(r"43([0-9]{1,12})(\[.*\])", packet)
            if not ack:
                raise ValueError("invalid ack")
            topic = self.pending.pop(int(ack[1]), None)
            data = _read(ack[2])[0]
            if data.get("error") == "not_found":
                return
            if topic is None:
                # A late acknowledgment cannot revive a removed pool. A
                # rate limit on a retired subscription still applies.
                if data.get("error") or data.get("ok") is False:
                    raise _Pause(_retry(str(data.get("retryAfterMs", 0))) / 1000)
                return
            # The SOL feed documents its snapshot (possibly null) as the ack.
            snapshot = topic[0] == SOL and "snapshot" in data and "ok" not in data
            if data.get("error") or not (data.get("ok") is True or snapshot):
                raise _Pause(_retry(str(data.get("retryAfterMs", 0))) / 1000)
            self.approved.add(topic)
            if topic[0] == SOL and isinstance(data.get("snapshot"), dict):
                self.event("sol_price", data["snapshot"])
        elif packet.startswith("42["):
            event, data = _read(packet[2:])
            if event == "subscription_error":
                raise _Pause(_retry(str(data.get("retryAfterMs", 0))) / 1000)
            self.event(event, data)
        elif packet != "2":
            raise ValueError("stream disconnected")

    def event(self, event, data):
        if not isinstance(data, dict):
            return
        at = data.get("timestamp" if event == "trade" else "time")
        if type(at) is not int or not 0 <= time.time() - at <= MAX_AGE:
            return
        if event == "sol_price" and _number(data.get("priceUSD")):
            self.sol[at] = data["priceUSD"]
            self.sol = {s: price for s, price in self.sol.items() if s >= time.time() - WINDOW - 30}
            return
        pool = data.get("pool")
        target = self.pools.get(pool)
        if (not target or self.wanted.get(pool) != target.mint or at < target.not_before
                or (event == "token_update" and (PRICE, pool) not in self.approved)
                or (event == "trade" and (TRADES, pool) not in self.approved)):
            return
        if event == "token_update":
            if data.get("quote") != WSOL or data.get("mint", target.mint) != target.mint:
                raise ValueError("pool quote mismatch")
            if _number(data.get("price")):
                target.quotes[at] = data["price"]
                target.quotes = {s: p for s, p in target.quotes.items() if s >= time.time() - WINDOW}
        elif event == "trade" and _trade(data, target.mint):
            target.append(data)

    def rows(self, c):
        pool = self.pools.get(c.pair)
        if (not pool or pool.mint != c.mint or self.wanted.get(c.pair) != c.mint
                or not {(SOL, ""), (PRICE, c.pair), (TRADES, c.pair)} <= self.approved):
            return []
        return pool.rows(self.sol, time.time())

    def summary(self):
        """Count usable data separately from a merely open connection."""
        if self.status != "streaming":
            return self.status
        now = time.time()
        seen = matched = 0
        for address, pool in self.pools.items():
            if self.wanted.get(address) != pool.mint:
                continue
            seen += sum(0 <= now - t["timestamp"] <= WINDOW for t in pool.trades.values() if t)
            if {(SOL, ""), (PRICE, address), (TRADES, address)} <= self.approved:
                matched += len(pool.rows(self.sol, now))
        if not seen:
            return "waiting for matching pool trades"
        if not matched and not self.sol:
            return f"waiting for SOL/USD for {seen} trades"
        return f"{matched}/{seen} trades matched to WSOL and USD prices"

    def active(self):
        return bool(self.wanted and _enabled() and time.monotonic() < self.until)

    async def receive(self, socket):
        try:
            packets = (await socket.exchange(timeout=32)).split("\x1e")
            for packet in packets:
                self.accept(packet)
            return "2" in packets
        except _Pause as pause:
            # A rotation POST could still be in flight. Preserve a provider
            # pause even if that write fails independently or is cancelled.
            socket.params.pop("sid", None)
            self.resume = max(self.resume, time.monotonic() + pause.delay)
            self.status = "access unavailable" if math.isinf(self.resume) else "cooldown"
            self.notify()
            raise
        finally:
            self.wake.set()

    async def poll(self, socket):
        # A quiet socket can hold a GET for 32 seconds. Wake its sole writer
        # on a genuine rotation, keeping the same GET and the same session.
        # Do not poll faster, interrupt the GET, or overlap writes.
        read = asyncio.create_task(self.receive(socket))
        try:
            while True:
                if read.done():
                    return read.result()
                if not self.active():
                    return None
                try:
                    async with asyncio.timeout(max(0., self.until - time.monotonic())):
                        await self.wake.wait()
                except TimeoutError:
                    # A new fallback request can extend the idle deadline.
                    continue
                if not read.done() and self.active():
                    await self.sync(socket)
        finally:
            if not read.done():
                read.cancel()
            await asyncio.gather(read, return_exceptions=True)

    async def run(self, client):
        socket = _Socket(client)
        self.status = "connecting"
        try:
            if self.active():
                await socket.connect()
            while self.active():
                await self.sync(socket)
                if not self.active():
                    break
                ping = await self.poll(socket)
                if ping is None or not self.active():
                    break
                if ping:
                    await socket.exchange("3")
                if self.approved and self.sol:
                    self.failures = 0
                self.status = "streaming"
                self.notify()
                await asyncio.sleep(0.75)  # batch busy pools instead of one poll per event
            self.status = "standby"
        except Exception as exc:
            self.failures = min(self.failures + 1, 5)
            delay = 60 * 2 ** (self.failures - 1)
            if isinstance(exc, _Pause):
                # No further request, even a disconnect packet, during a provider pause.
                socket.params.pop("sid", None)
                delay = max(delay, exc.delay)
            self.resume = max(self.resume, time.monotonic() + delay)
            self.status = "access unavailable" if math.isinf(self.resume) else "cooldown"
        finally:
            self.restarted = True
            self.reset()
            self.notify()
            try:
                await socket.close()
            except _Pause as pause:
                self.resume = max(self.resume, time.monotonic() + pause.delay)


_feeds: WeakKeyDictionary[httpx.AsyncClient, _Feed] = WeakKeyDictionary()


def watch_pools(client, ranked):
    """Stage exact ranked pools only. No connection unless the main source fails."""
    feed = _feeds.setdefault(client, _Feed())
    wanted = {c.pair: c.mint for c in ranked if _eligible(c) and _enabled()}
    feed.stage(dict(list(wanted.items())[:MAX_POOLS]))


def shrine_status(client):
    feed = _feeds.get(client)
    return (feed.summary() if feed else "standby") if _enabled() else "disabled"


def has_recent_sample(client, c: Candidate) -> bool:
    """Scheduling hint only. Never start, extend or consume a subscription.

    A healthy pool with recent, priced participation can yield a scarce
    primary request to an equally promising market with no backup. The
    actual inspection must separately fetch and validate its own sample.
    """
    feed = _feeds.get(client)
    if (not feed or not feed.task or feed.task.done() or feed.status != "streaming"
            or not feed.active() or time.monotonic() < feed.resume
            or c.pair not in feed.epochs or not _eligible(c)):
        return False
    pool = feed.pools.get(c.pair)
    now = time.time()
    if not pool:
        return False
    recent = {t["signature"] for t in pool.trades.values()
              if t is not None and 0 <= now - t["timestamp"] <= MAX_AGE}
    fills = [row["attributes"] for row in feed.rows(c) if row["id"] in recent]
    return (len({t["tx_from_address"] for t in fills}) >= 10
            and any(t["kind"] == "sell" and t["tx_from_address"] != c.creator for t in fills))


def _start(client, c):
    feed = _feeds.get(client)
    if (not feed or not _enabled() or not _eligible(c) or feed.wanted.get(c.pair) != c.mint
            or time.monotonic() < feed.resume):
        return None
    feed.until = time.monotonic() + IDLE_SECONDS
    if not feed.task or feed.task.done():
        loop = asyncio.get_running_loop()
        feed.task = loop.create_task(feed.run(client), name="public-shrine-tape")
    return feed


def warm_fallback(client, c):
    """Optional startup on primary unavailability. This grants no evidence."""
    try:
        _start(client, c)
    except Exception:
        # A failed warm-up must not interrupt the audit or its vetoes.
        return


async def fallback(client, c, budget=2.7):
    """Bound first-sample wait. Empty data never authorizes a trade."""
    if budget <= 0 or not (feed := _start(client, c)):
        return []
    epoch = feed.epochs.get(c.pair)
    task = feed.task

    def valid():
        return (epoch is not None and feed.epochs.get(c.pair) is epoch and feed.task is task
                and not task.done() and feed.active() and time.monotonic() >= feed.resume
                and _eligible(c))

    try:
        async with asyncio.timeout(min(2.7, budget)):
            while valid():
                # Ten fills can come from one wallet. Wait for participation
                # only, never for a particular direction, net flow or vote.
                rows = feed.rows(c)
                if len({row["attributes"]["tx_from_address"] for row in rows}) >= 10:
                    return rows
                await feed.changed.wait()
    except TimeoutError:
        pass
    return feed.rows(c) if valid() else []


async def close_shrine(client):
    feed = _feeds.pop(client, None)
    if feed and feed.task:
        feed.task.cancel()
        await asyncio.gather(feed.task, return_exceptions=True)
