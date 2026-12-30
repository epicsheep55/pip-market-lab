"""Binance Web3 public discovery and display context. Never voting evidence.

These are the fixed public market queries documented in Binance's
binance-skills-hub/skills/binance-web3/{meme-rush,crypto-market-rank}.
They take no user, wallet or candidate identifiers. The scanner must fetch
a fresh DEX quote and independent evidence for every discovered mint.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from types import MappingProxyType
from typing import Mapping
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey

from core.models import Candidate
from data.discovery import SKIP
from data.public_links import token_links
from live.tokens import USDC

_BASE = "https://web3.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/market/token/pulse/"
_SOL = "CT_501"
_QUERIES = (
    ("rank/list/ai", {"chainId": _SOL, "rankType": 30, "limit": 100,
                      "liquidityMin": "10000", "tokenAgeMax": 1440}),
    ("unified/rank/list/ai", {"chainId": _SOL, "rankType": 10, "period": 20,
                              "page": 1, "size": 100}),
    ("social/hype/rank/leaderboard/ai?chainId=CT_501&targetLanguage=en&timeRange=1", None),
    # Binance meme-rush protocol 1001 = Pump.fun, rank 30 = migrated.
    # pairAnchorFilter targets native USDC. Verify the returned anchor again,
    # then pass ONLY the mint to independent deepest-pool discovery.
    ("rank/list/ai", {"chainId": _SOL, "rankType": 30, "protocol": [1001], "limit": 100,
                      "liquidityMin": "25000",
                      "pairAnchorFilter": {_SOL: {"pairAnchorAddress": [USDC]}}}),
)
_CACHE_SECONDS = 180
_USDC_SECONDS = 360
_MAX_BYTES = 1_000_000
_TIMEOUT = 2.5


def _obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def _pubkey(value) -> str:
    if isinstance(value, str) and 32 <= len(value) <= 44 and value not in SKIP:
        try:
            if str(Pubkey.from_string(value)) == value:
                return value
        except ValueError:
            pass
    return ""


def _stamp(ms, now: float) -> int:
    if type(ms) is int and 1_500_000_000_000 <= ms <= now * 1000:
        return ms // 1000
    return 0


def _when(stamp: int) -> str:
    return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%d %H:%M UTC")


@dataclass(frozen=True)
class _Profile:
    x: str
    tg: str
    summary: tuple[str, ...]
    developer: str
    dev_notes: tuple[str, ...]


@dataclass(frozen=True)
class PublicContext:
    leads: tuple[str, ...] = ()
    status: str = "unavailable"
    _profiles: Mapping[str, _Profile] = field(default_factory=dict, repr=False)
    _expires: float = 0
    baseline: tuple[str, ...] = ()
    flow_ids: tuple[str, ...] = field(default=(), repr=False)
    _flow_reserve: tuple[str, ...] = field(default=(), repr=False)

    def fresh_flow_ids(self, *, excluded=(), requested=None) -> tuple[str, ...]:
        """Fill one discovery batch after overlap, or recheck its IDs after the DEX read."""
        now = time.monotonic()
        if (type(self._expires) not in (int, float)
                or not now < self._expires <= now + _CACHE_SECONDS
                or type(self.flow_ids) is not tuple or len(self.flow_ids) > 30
                or type(self._flow_reserve) is not tuple or len(self._flow_reserve) > 70
                or (self._flow_reserve and len(self.flow_ids) != 30)):
            return ()
        ranked = self.flow_ids + self._flow_reserve
        if not all(_pubkey(m) for m in ranked) or len(set(ranked)) != len(ranked):
            return ()
        return tuple(m for m in ranked if m not in excluded
                     and (requested is None or m in requested))[:30]

    def apply(self, c: Candidate) -> Candidate:
        """Fill missing canonical links and add one note. Preserve all voter inputs."""
        profile = self._profiles.get(c.mint)
        if c.source != "live" or not profile or time.monotonic() >= self._expires:
            return c
        details = profile.summary
        if c.creator and c.creator != profile.developer and profile.developer:
            details += ("developer ID differs",)
        else:
            details += profile.dev_notes
        notes = c.notes
        if details:
            note = "Binance Web3 · context only · " + " · ".join(details)
            if note not in notes:
                notes += (note,)
        return replace(c, notes=notes, x_link=c.x_link or profile.x, tg_link=c.tg_link or profile.tg)


def _index(rows, *, hype: bool = False) -> dict[str, dict]:
    # Drop conflicting or duplicate entries rather than merging uncertain identities.
    result, seen = {}, set()
    for item in rows[:100]:
        row = _obj(item)
        meta = _obj(row.get("metaInfo")) if hype else row
        mint = _pubkey(meta.get("contractAddress"))
        if not mint or meta.get("chainId") != _SOL:
            continue
        if mint in seen:
            result.pop(mint, None)
            continue
        seen.add(mint)
        result[mint] = row
    return result


def _value(value) -> Decimal:
    """Public ranking fields are often decimal strings. Invalid values cannot earn priority."""
    if type(value) not in (int, float, str) or (type(value) is int and value.bit_length() > 54):
        return Decimal(-1)
    raw = str(value)
    if len(raw) > 50 or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,33})?", raw):
        return Decimal(-1)
    return Decimal(raw)


def _usdc_leads(rows, now: float) -> tuple[str, ...]:
    """Older, already migrated USDC opportunities are absent from the one-day list."""
    result = []
    for mint, row in _index(rows).items():
        created = _stamp(row.get("createTime"), now)
        migrated = _stamp(row.get("migrateTime"), now)
        if (type(row.get("protocol")) is int and row["protocol"] == 1001
                and row.get("pairAnchorAddress") == USDC
                and type(row.get("migrateStatus")) is int and row["migrateStatus"] == 1
                and 0 < created <= migrated and 600 <= now - migrated <= 7 * 86400
                and _value(row.get("liquidity")) >= 25_000):
            result.append(mint)
    return tuple(result)


def _activity(row: dict) -> tuple | None:
    """Validate the existing five-minute panel before choosing any discovery IDs."""
    counts = [_value(row.get(field)) for field in
              ("count5m", "count5mBuy", "count5mSell", "uniqueTrader5m")]
    if not all(0 < v <= 10**9 and v == int(v) for v in counts):
        return None
    count, buys, sells, traders = counts
    if count != buys + sells or count < 20 or not 10 <= traders <= count:
        return None
    volume, bought, sold = (_value(row.get(field))
                            for field in ("volume5m", "volume5mBuy", "volume5mSell"))
    depth = _value(row.get("liquidity"))
    if (volume < 1000 or bought <= 0 or sold <= 0 or depth < 25_000
            or abs(volume - bought - sold) > Decimal("0.01")):
        return None
    return count, buys, traders, volume, bought, sold, depth


def _flow_rank(row: dict) -> tuple | None:
    """Seek broad participation and buy flow across the entire existing 5m list.

    Trader breadth is a discovery preference. No aggregate can prove that
    wallets are independent, exclude churn, or establish large-wallet flow.
    """
    if not (activity := _activity(row)):
        return None
    count, buys, traders, volume, bought, _, _ = activity
    if (not 52 * count <= 100 * buys <= 85 * count
            or not 52 * volume <= 100 * bought <= 90 * volume
            or not 0 <= _value(row.get("percentChange5m")) <= 25):
        return None
    protocols = row.get("protocols")
    pump = isinstance(protocols, list) and any(type(p) is int and p == 1001 for p in protocols)
    return pump, traders / count, volume


def _flow_ids(trends: dict[str, dict], *, include_reserve=False) -> tuple[str, ...]:
    """Warm additional Pump.fun baselines from already downloaded trend rows.

    A temporary decline need not erase the chance to measure a later recovery.
    Only fresh DEX evidence can establish actual turnover on the target pool.
    """
    ranks = {}
    for mint, row in trends.items():
        if (not isinstance(row, dict) or row.get("chainId") != _SOL
                or not mint or _pubkey(row.get("contractAddress")) != mint):
            continue
        protocols = row.get("protocols")
        if (not isinstance(protocols, list) or len(protocols) != 1
                or type(protocols[0]) is not int or protocols[0] != 1001
                or not (activity := _activity(row))):
            continue
        count, buys, traders, volume, bought, sold, depth = activity
        # Gross buying below $750 cannot support $750 of large-wallet net buying
        # over the same interval. Exclude it from this optional discovery queue.
        if bought < 750:
            continue
        change = row.get("percentChange5m")
        if ((isinstance(change, str) and change.startswith("-"))
                or (type(change) in (int, float) and change < 0)):
            if not 0 <= _value(change[1:] if isinstance(change, str) else -change) <= 100:
                continue
            rising = False  # A watch can warm while a declining market is out of range.
        else:
            value = _value(change)
            if value < 0:
                continue
            rising = value <= 25
        directional = 52 * count <= 100 * buys <= 85 * count
        dollars = 52 * volume <= 100 * bought <= 90 * volume
        ranks[mint] = (directional and dollars and rising, directional, dollars,
                       bought - sold >= 750, rising, depth >= 100_000, traders / count, volume)
    return tuple(sorted(ranks, key=ranks.get, reverse=True)[:100 if include_reserve else 30])


def _leads(mature, trends, hype, direct, flow) -> tuple[str, ...]:
    # Preserve the first 12 recent launches, eight trend leaders and four
    # social leads. The six remaining slots are shared with the two new
    # shortlists. Duplicates cannot displace another discovery opportunity.
    first = [*list(trends)[:8], *list(hype)[:4]]
    reserved = set(mature[:12]).union(first)
    additions = []
    for extra in (direct, flow):
        chosen = [m for m in extra if m not in reserved][:3]
        additions.extend(chosen)
        reserved.update(chosen)
    # No extra leads means the original ordering, including DEX batch boundaries.
    order = [*mature[:18 - len(additions)], *first, *additions, *mature, *trends, *hype]
    return tuple(dict.fromkeys(order))[:30]


def _profile(launch: dict, trend: dict, hype: dict, now: float) -> _Profile:
    links = []
    for kind in ("twitter", "telegram"):
        links.append({"type": kind, "url": _obj(launch.get("socials")).get(kind)})
        urls = _obj(trend.get("previewLink")).get("x" if kind == "twitter" else kind)
        if isinstance(urls, list):
            links.extend({"type": kind, "url": url} for url in urls[:8])
    clean = token_links(links)
    details, dev = [], []
    if launch:
        details.append("migration listed " + _when(_stamp(launch.get("migrateTime"), now)))
        if type(launch.get("tagInsiderWashTrading")) is int and launch["tagInsiderWashTrading"] == 1:
            details.append("possible insider wash trading")
        # This can predate creation and is not a verified mention of this mint.
        first = _stamp(launch.get("firstTweetTime"), now)
        if first:
            details.append("project X date " + _when(first))
    sentiment = _obj(hype.get("socialHypeInfo")).get("sentiment")
    if sentiment in ("Positive", "Negative", "Neutral"):
        details.append(f"24h social mood {sentiment.lower()}")
    owners = {_pubkey(launch.get("devAddress")),
              _pubkey(_obj(trend.get("metaInfo")).get("creatorAddress"))} - {""}
    owner = next(iter(owners)) if len(owners) == 1 else ""
    if len(owners) > 1:
        details.append("developer IDs disagree")
    if owner and owner == _pubkey(_obj(trend.get("metaInfo")).get("creatorAddress")):
        count = trend.get("devTokens")
        if type(count) is int and 0 < count <= 1_000_000:
            dev.append(f"{count} tokens linked to developer")
    if owner and owner == _pubkey(launch.get("devAddress")):
        count = launch.get("devMigrateCount")
        if not dev and type(count) is int and 0 < count <= 1_000_000:
            dev.append(f"{count} migrations linked to developer")
        for key, value, label in (("tagDevWashTrading", 1, "possible developer wash trading"),
                                  ("devPosition", 2, "developer exit reported")):
            if type(launch.get(key)) is int and launch[key] == value:
                dev.append(label)
    return _Profile(clean["x_link"], clean["tg_link"], tuple(details), owner, tuple(dev))


@dataclass
class _Cache:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    until: float = 0
    context: PublicContext = field(default_factory=PublicContext)
    standard: PublicContext = field(default_factory=PublicContext)
    usdc_until: float = 0
    usdc_ids: tuple[str, ...] = ()
    usdc_error: str = ""


_cache = WeakKeyDictionary()


def _backoff(value: str) -> float:
    if value.isascii() and value.isdigit() and len(value) <= 10:
        return int(value)
    try:
        return parsedate_to_datetime(value).timestamp() - time.time()
    except (ValueError, TypeError, OverflowError, OSError):
        return _CACHE_SECONDS


async def _panel(client: httpx.AsyncClient, index: int) -> tuple[list, str, float]:
    path, body = _QUERIES[index]
    # Explicit requests skip the client's default cookies, headers and query strings.
    request = httpx.Request("POST" if body else "GET", _BASE + path, json=body,
                            headers={"Accept": "application/json", "Accept-Encoding": "identity"})
    try:
        async with asyncio.timeout(_TIMEOUT):
            response = await client.send(request, stream=True, auth=None, follow_redirects=False)
            try:
                code = response.status_code
                if code != 200:
                    delay = _backoff(response.headers.get("retry-after", ""))
                    if code in (401, 403, 451):
                        delay = float("inf")
                    elif code == 418:
                        delay = max(delay, 86400)
                    return [], f"HTTP {code}", delay
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    return [], "encoding", 0
                if "application/json" != response.headers.get("content-type", "").split(";")[0].lower():
                    return [], "non-JSON response", 0
                buf = bytearray()
                async for part in response.aiter_bytes(65536):
                    buf.extend(part)
                    if len(buf) > _MAX_BYTES:
                        return [], "oversized", 0
                now = time.time()
                raw = response.headers.get("date")
                date = parsedate_to_datetime(raw).timestamp() if raw else now
                age = int(response.headers.get("age", "0"))
                if not (0 <= age <= 120 and -30 <= now - date <= 120):
                    return [], "stale", 0
                obj = _obj(json.loads(buf))
                if obj.get("code") != "000000" or obj.get("success", True) is not True:
                    return [], "provider error", 0
                rows = obj.get("data")
                if index in (1, 2):
                    rows = _obj(rows).get("tokens" if index == 1 else "leaderBoardList")
                if not isinstance(rows, list):
                    return [], "invalid list", 0
                return rows, "", 0
            finally:
                await response.aclose()
    except TimeoutError:
        return [], "timeout", 0
    except Exception:
        # Optional metadata must never erase a live price or leak provider error text.
        return [], "unavailable", 0


async def market_context(client: httpx.AsyncClient) -> PublicContext:
    """Three fixed public calls per 3 min, one USDC list per 6 min. Shared backoff."""
    cache = _cache.setdefault(client, _Cache())
    async with cache.lock:
        tick = time.monotonic()
        if tick < cache.until:
            if tick >= cache.context._expires:
                return PublicContext(status="public feed on cooldown")
            if tick >= cache.usdc_until:
                return cache.standard
            return cache.context
        direct_due = tick >= cache.usdc_until
        panels = await asyncio.gather(*(_panel(client, i) for i in range(4 if direct_due else 3)))
        now, tick = time.time(), time.monotonic()
        cache.until = tick + max(_CACHE_SECONDS, *(delay for _, _, delay in panels))
        if direct_due:
            direct_rows, cache.usdc_error, _ = panels[3]
            cache.usdc_ids = _usdc_leads(direct_rows, now)
            cache.usdc_until = tick + _USDC_SECONDS
        launches = {}
        for mint, row in _index(panels[0][0]).items():
            migrated = _stamp(row.get("migrateTime"), now)
            created = _stamp(row.get("createTime"), now)
            if (type(row.get("migrateStatus")) is int and row["migrateStatus"] == 1
                    and 0 <= now - migrated <= 86400
                    and (row.get("createTime") is None or 0 < created <= migrated)):
                launches[mint] = row
        trends = _index(panels[1][0])
        hype = _index(panels[2][0], hype=True)
        # One DEX batch, independent of the number of optional lists.
        mature = [m for m, r in launches.items() if now - _stamp(r.get("migrateTime"), now) >= 600]
        ranks = {m: rank for m, row in trends.items() if (rank := _flow_rank(row))}
        flow = sorted(ranks, key=ranks.get, reverse=True)
        baseline = _leads(mature, trends, hype, (), ())
        regular = _leads(mature, trends, hype, (), flow)
        direct = cache.usdc_ids if tick < cache.usdc_until else ()
        leads = _leads(mature, trends, hype, direct, flow)
        # Decline the extra queue on oversized pages. A duplicate beyond the
        # documented first 100 rows could otherwise masquerade as a unique ID.
        flow_ids = _flow_ids(trends, include_reserve=True) if len(panels[1][0]) <= 100 else ()
        profiles = {m: _profile(launches.get(m, {}), trends.get(m, {}), hype.get(m, {}), now)
                    for m in launches.keys() | trends.keys() | hype.keys()}
        parts = []
        for label, records, (_, error, _) in zip(("migrated", "trending", "24h social"),
                                                (launches, trends, hype), panels):
            parts.append(f"{label} {error or len(records)}")
        # An irregular scan can cross the USDC expiry before the next normal
        # refresh. Keep the standard selection to drop expired IDs on time.
        def context(ids, detail):
            status = " / ".join([f"{len(ids)} leads", *parts, f"USDC {detail}"])
            return PublicContext(ids, status, MappingProxyType(profiles), tick + _CACHE_SECONDS,
                                 baseline, flow_ids[:30], flow_ids[30:])
        cache.standard = context(regular, "waiting for refresh")
        cache.context = context(leads, cache.usdc_error or f"{len(set(direct).intersection(leads))} leads")
        return cache.context
