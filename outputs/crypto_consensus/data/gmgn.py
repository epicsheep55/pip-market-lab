"""Read-only GMGN Solana observations.

Only three public-address GET routes are reachable. Provider text, arbitrary
addresses, unsupported fields and session credentials never reach the ballot.
See docs/GMGN.md for provenance, limits and the scope of this evidence.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import Candidate, MAX_AGE
from data.evidence import LARGE_SWAP_USD, WINDOW
from data.local_access import _valid as valid_query_key

_HOST = "https://openapi.gmgn.ai"
_ROUTES = {
    # Key, GET path, address parameter and documented request weight.
    "token": ("/v1/token/info", "address", 1),
    "launches": ("/v1/user/created_tokens", "wallet_address", 2),
    "sales": ("/v1/user/wallet_activity", "wallet_address", 3),
}
_MAX_BYTES = 512_000
_MAX_PER_MINUTE = 30
_DEFAULT_PER_MINUTE = 18
_WEIGHT_RATE = 5
_QUERY_SECONDS = 8
_TOTAL_SECONDS = 11.5


def market_client(transport=None) -> httpx.AsyncClient:
    """GMGN supports IPv4 only. Preserve TLS, SNI and host checks on every route.

    The host also advertises IPv6. Bind only its specific outbound transport
    to the IPv4 wildcard. A supplied test transport must handle every request.
    """
    mounts = None if transport is not None else {
        _HOST: httpx.AsyncHTTPTransport(local_address="0.0.0.0", trust_env=False)
    }
    return httpx.AsyncClient(transport=transport, mounts=mounts, timeout=4.0,
                             follow_redirects=False, trust_env=False,
                             headers={"Accept": "application/json"})


class _Unavailable(Exception):
    """Only use fixed displayable labels here, never provider error messages."""


@dataclass
class _Budget:
    gate: asyncio.Lock = field(default_factory=asyncio.Lock)
    attempts: deque = field(default_factory=deque)
    next_at: float = 0
    retry_at: float = 0
    block: str = ""
    last: str = "ready"
    denied_key: int | None = None
    flags: dict[tuple[str, str], tuple[float, int]] = field(default_factory=dict)

    def prune(self, now: float) -> None:
        while self.attempts and self.attempts[0] <= now - 60:
            self.attempts.popleft()
        self.flags = {k: v for k, v in self.flags.items() if v[0] > now}

    def delay(self, seconds: float, reason: str) -> None:
        until = time.monotonic() + seconds
        if until >= self.retry_at:
            self.retry_at, self.block = until, reason

    async def reserve(self, weight: int, limit: int) -> None:
        async with self.gate:
            # Pace by documented route weight. Recheck cooldown after waiting
            # in case another in-flight response just exhausted a quota.
            while True:
                now = time.monotonic()
                self.prune(now)
                if self.retry_at > now:
                    raise _Unavailable(self.block)
                if len(self.attempts) >= limit:
                    raise _Unavailable("local minute cap")
                if self.next_at <= now:
                    self.attempts.append(now)
                    self.next_at = now + weight / _WEIGHT_RATE
                    return
                await asyncio.sleep(self.next_at - now)


_budgets: WeakKeyDictionary[httpx.AsyncClient, _Budget] = WeakKeyDictionary()


def _configuration() -> tuple[str, int]:
    if os.getenv("ENABLE_GMGN", "").strip().lower() != "true":
        return "off", 0
    key = os.getenv("GMGN_API_KEY", "")
    if not key:
        return "query key needed", 0
    if not valid_query_key(key):
        return "invalid query key", 0
    raw = os.getenv("GMGN_MAX_REQUESTS_PER_MINUTE", str(_DEFAULT_PER_MINUTE))
    if not re.fullmatch(r"[0-9]{1,2}", raw) or not 1 <= int(raw) <= _MAX_PER_MINUTE:
        return "invalid minute cap", 0
    return "", int(raw)


def gmgn_status(client: httpx.AsyncClient) -> str:
    """Safe, short status for the dashboard's source list."""
    error, limit = _configuration()
    if error:
        return error
    state = _budgets.get(client)
    if state is None:
        return "ready"
    now = time.monotonic()
    state.prune(now)
    label = state.block if state.retry_at > now else state.last
    return f"{label} / {len(state.attempts)} of {limit} reads in 60s"


def _address(value: object) -> bool:
    if not isinstance(value, str) or not 32 <= len(value) <= 44:
        return False
    try:
        return str(Pubkey.from_string(value)) == value
    except ValueError:
        return False


def _txid(value: object) -> bool:
    if not isinstance(value, str) or not 64 <= len(value) <= 88:
        return False
    try:
        return str(Signature.from_string(value)) == value and value != "1" * 64
    except ValueError:
        return False


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 1_000_000_000 else None


def _stamp(value: object, now: float) -> int | None:
    return value if type(value) is int and 1_500_000_000 <= value <= now else None


def _usd(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    # Ignore opaque values, signs, unusual exponents and invalid units.
    if not re.fullmatch(r"[0-9]{1,13}(?:\.[0-9]{1,14})?", str(value)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if 0 < amount <= 10**12 else None


def _obj(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _unique(pairs: list[tuple]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("ambiguous object")
    return data


def _cooldown(headers: httpx.Headers, body: dict) -> float:
    # GMGN resets are Unix seconds. Retry-After uses a delay or HTTP date.
    now = time.time()
    waits = []
    for reset in (headers.get("x-ratelimit-reset"), body.get("reset_at")):
        if re.fullmatch(r"[0-9]{1,12}", str(reset)) and int(reset) > now:
            waits.append(int(reset) - now)
    raw = headers.get("retry-after", "")
    if re.fullmatch(r"[0-9]{1,12}", raw):
        waits.append(int(raw))
    elif raw:
        try:
            date = parsedate_to_datetime(raw)
            if date.tzinfo and date.timestamp() > now:
                waits.append(date.timestamp() - now)
        except (ValueError, TypeError, OSError, OverflowError):
            pass
    return max(waits, default=300) + 1


def _fresh(headers: httpx.Headers) -> bool:
    """A cache or proxy may have supplied a stale observation."""
    try:
        if not 0 <= int(headers.get("age", "0")) <= MAX_AGE:
            return False
        if "date" in headers:
            date = parsedate_to_datetime(headers["date"])
            return bool(date.tzinfo) and -5 <= time.time() - date.timestamp() <= MAX_AGE
        return True
    except (ValueError, OverflowError, OSError, TypeError):
        return False


async def _read_body(response: httpx.Response) -> dict:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        return {}
    if not 0 <= int(response.headers.get("content-length", "0")) <= _MAX_BYTES:
        return {}
    buf = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=16384):
        if len(buf) + len(chunk) > _MAX_BYTES:
            return {}
        buf.extend(chunk)
    try:
        return _obj(json.loads(buf, object_pairs_hook=_unique))
    except (ValueError, RecursionError):
        return {}


async def _query(client: httpx.AsyncClient, budget: _Budget, limit: int, route: str,
                 address: str) -> dict:
    path, field_name, weight = _ROUTES[route]
    key = os.environ.get("GMGN_API_KEY", "")
    # A corrected local credential can recover access. Never reset quotas,
    # regional blocks or the rolling minute window on credential rotation.
    if (budget.block == "access denied" and budget.denied_key is not None
            and budget.denied_key != hash(key)):
        budget.retry_at, budget.block, budget.denied_key = 0, "", None
    await budget.reserve(weight, limit)
    if _configuration()[0] or os.environ.get("GMGN_API_KEY") != key:
        raise _Unavailable("query settings changed")
    params = {"chain": "sol", field_name: address, "timestamp": int(time.time()),
              "client_id": str(uuid.uuid4())}
    if route == "sales":
        params.update({"type": "sell", "limit": 20})
    # A fresh Request does not inherit unrelated cookies, headers or query
    # parameters from the shared feed client. Never put a key in its URL.
    headers = {"X-APIKEY": key, "Cache-Control": "no-cache",
               "Accept": "application/json", "Accept-Encoding": "identity",
               "Content-Type": "application/json", "User-Agent": "Pip-Research/1.0"}
    request = httpx.Request("GET", _HOST + path, params=params, headers=headers)
    try:
        async with asyncio.timeout(3):
            response = await client.send(request, auth=None, follow_redirects=False, stream=True)
            try:
                status = response.status_code
                body = await _read_body(response) if status in (200, 429) else {}
            finally:
                await response.aclose()
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, RecursionError):
        budget.delay(30, "provider unavailable")
        raise _Unavailable("provider unavailable") from None
    if (status == 429 or body.get("code") == 429
            or body.get("error") in ("RATE_LIMIT_EXCEEDED", "RATE_LIMIT_BANNED",
                                     "RATE_LIMIT_BANNED_MAX", "ERROR_RATE_LIMIT_BLOCKED")):
        budget.delay(_cooldown(response.headers, body), "rate limited")
        raise _Unavailable("rate limited")
    if status in (401, 403, 451) or body.get("error") == "PLAN_UPGRADE_REQUIRED":
        budget.denied_key = hash(key) if status in (401, 403) else None
        budget.delay(math.inf, "access denied")
        raise _Unavailable("access denied")
    if not _fresh(response.headers):
        budget.delay(60, "stale response")
        raise _Unavailable("stale response")
    if (status != 200 or type(body.get("code")) is not int or body["code"] != 0
            or not isinstance(body.get("data"), dict)):
        budget.delay(60, "invalid response")
        raise _Unavailable("invalid response")
    data = body["data"]
    if set(data) == {"data"}:
        data = _obj(data["data"])
    if data.get("chain", "sol") != "sol":
        raise _Unavailable("chain mismatch")
    return data

def _launches(data: dict, creator: str, mint: str, created: int | None, now: float) -> dict:
    """Return strictly older launches, never treat a truncated list as clean."""
    rows = data.get("tokens")
    if (data.get("wallet_address", creator) != creator or data.get("creator", creator) != creator
            or _obj(data.get("creator_ath_info")).get("creator", creator) != creator):
        raise _Unavailable("creator mismatch")
    if not isinstance(rows, list) or len(rows) > 101:
        raise _Unavailable("missing launch history")
    inner, opened = _count(data.get("inner_count")), _count(data.get("open_count"))
    total = inner + opened if inner is not None and opened is not None else None
    claims = {}
    for row in rows:
        item = _obj(row)
        token = item.get("token_address")
        started = _stamp(item.get("create_timestamp"), now)
        if (not _address(token) or token in claims or not started
                or item.get("chain") != "sol" or item.get("creator", creator) != creator):
            raise _Unavailable("ambiguous launches")
        claims[token] = started
    # The current mint anchors the join to this wallet's launch list.
    if not created or claims.get(mint) != created:
        raise _Unavailable("launch identity unconfirmed")
    previous = sorted((t for t in claims if claims[t] < created), key=claims.get, reverse=True)
    complete = (0 < len(previous) <= 3 and total == len(claims) == len(previous) + 1
                and not data.get("next"))
    return {"prior_mints": previous[:3], "reported_launches": total,
            "observed_launches": len(claims), "complete_list": complete,
            "starts": {t: claims[t] for t in previous[:3]}}


def _sales(data: dict, creator: str, mint: str, created: int | None, starts: dict,
           now: float) -> dict:
    """Limited sell sample. Only corroborated adverse events affect the vote."""
    if data.get("wallet_address", creator) != creator:
        raise _Unavailable("wallet mismatch")
    rows = data.get("activities")
    if not isinstance(rows, list) or len(rows) > 20:
        raise _Unavailable("missing activity")
    flows: dict[str, Decimal] = {}
    seen = set()
    for row in rows:
        item = _obj(row)
        token = _obj(item.get("token"))
        address = token.get("address")
        stamp = _stamp(item.get("timestamp"), now)
        txid = item.get("tx_hash")
        amount = _usd(item.get("cost_usd"))
        if (item.get("event_type", item.get("type")) != "sell"
                or item.get("wallet_address", creator) != creator
                or item.get("chain", "sol") != "sol" or token.get("chain", "sol") != "sol"
                or not _address(address) or not _txid(txid) or txid in seen
                or stamp is None or amount is None):
            continue
        if address == mint:
            if now - stamp > WINDOW or (created and stamp < created):
                continue
        elif address not in starts or not 0 <= stamp - starts[address] <= WINDOW:
            continue
        seen.add(txid)
        flows[address] = flows.get(address, Decimal(0)) + amount
    alerts = sum(usd >= Decimal(str(LARGE_SWAP_USD)) for usd in flows.values())
    # "No flags observed in one page" is never a clean-history result.
    return {"sell_page_rows": len(rows), "has_more_sales": bool(data.get("next")),
            "matched_sales": len(seen), "sell_flags": alerts or None,
            "recent_sell_usd": float(flows[mint]) if mint in flows else None}


def _snapshot(status: str) -> dict:
    """Output schema uses only controlled labels and validated public values."""
    return {"status": status, "coverage": {"token": "missing", "pool": "unknown",
            "creator": "unknown", "launches": "missing", "sales": "missing"},
            "mint": None, "pool": None, "creator": None, "holder_count": None,
            "smart_wallets": None, "whale_wallets": None, "reported_launches": None,
            "observed_launches": None, "prior_mints": [], "complete_list": False,
            "sell_page_rows": None, "has_more_sales": None, "matched_sales": None,
            "recent_sell_usd": None, "sell_flags": None}


async def gmgn_lookup(client: httpx.AsyncClient, mint: str, creator: str = "",
                      pool: str = "") -> dict:
    """Fetch one curated research summary. Expose no arbitrary query path."""
    error, limit = _configuration()
    if error:
        return _snapshot(error)
    if (not _address(mint) or (creator != "" and not _address(creator))
            or (pool != "" and not _address(pool))):
        return _snapshot("invalid Solana address")
    state = _budgets.setdefault(client, _Budget())
    result = _snapshot("partial")
    coverage = result["coverage"]
    try:
        async with asyncio.timeout(_QUERY_SECONDS):
            info = await _query(client, state, limit, "token", mint)
            if info.get("address") != mint:
                raise _Unavailable("mint mismatch")
            coverage["token"] = "matched"
            result["mint"] = mint
            result["holder_count"] = _count(info.get("holder_count"))
            tags = _obj(info.get("wallet_tags_stat"))
            for name in ("smart_wallets", "whale_wallets"):
                result[name] = _count(tags.get(name))
            observed_pool = info.get("biggest_pool_address") or _obj(info.get("pool")).get("pool_address")
            if _address(observed_pool):
                result["pool"] = observed_pool
                coverage["pool"] = ("reported" if not pool else
                                    "matched" if pool == observed_pool else "different primary pool")
            dev = _obj(info.get("dev"))
            owner = dev.get("creator_address")
            if not _address(owner):
                raise _Unavailable("missing creator")
            if creator and owner != creator:
                coverage["creator"] = "conflict"
                raise _Unavailable("creator mismatch")
            coverage["creator"] = "matched" if creator else "reported"
            result["creator"] = owner
            created = _stamp(info.get("creation_timestamp"), time.time())
            launches = await _query(client, state, limit, "launches", owner)
            starts = {}
            try:
                history = _launches(launches, owner, mint, created, time.time())
                starts = history.pop("starts")
                result.update(history)
                if (_count(dev.get("creator_open_count")) or 0) > len(result["prior_mints"]):
                    result["complete_list"] = False
                coverage["launches"] = "full list" if result["complete_list"] else "sample"
            except _Unavailable as exc:
                coverage["launches"] = str(exc)
            activity = await _query(client, state, limit, "sales", owner)
            result.update(_sales(activity, owner, mint, created, starts, time.time()))
            coverage["sales"] = "sample"
            result["status"] = "sampled" if result["observed_launches"] else "partial"
    except _Unavailable as exc:
        result["status"] = str(exc)
    except TimeoutError:
        result["status"] = "timeout"
    except Exception:
        # Optional feeds must not export raw remote errors or pollute ballots.
        result["status"] = "provider unavailable"
    state.last = result["status"]
    return result


def _apply(client: httpx.AsyncClient, c: Candidate, result: dict) -> Candidate:
    """Holder counts describe inventory. They cannot replace actual net buying."""
    state = _budgets.setdefault(client, _Budget())
    now = time.monotonic()
    state.prune(now)
    scope = (c.mint, c.creator)
    notes = [result["status"]]
    if result["smart_wallets"] is not None:
        notes.append(f'{result["smart_wallets"]} smart holders')
    if result["whale_wallets"] is not None:
        notes.append(f'{result["whale_wallets"]} whale holders')
    if result["coverage"]["pool"] == "different primary pool":
        notes.append("different primary pool")
    if result["observed_launches"] is not None:
        notes.append(f'{result["observed_launches"]} launches sampled')
    if result["coverage"]["creator"] == "conflict":
        # Conflicting identities cannot support a favorable creator vote.
        # A previous adverse observation is still a veto.
        c = replace(c, dev_rugs=c.dev_rugs or None, dev_dumps=c.dev_dumps or None)
    if result["coverage"]["creator"] == "matched" and result["sell_flags"]:
        previous = state.flags.get(scope, (0, 0))[1]
        state.flags[scope] = (now + WINDOW, max(previous, result["sell_flags"]))
        notes.append("creator sale threshold reached")
    elif scope in state.flags:
        notes.append("prior sale flag retained")
    if scope in state.flags:
        c = replace(c, dev_dumps=max(c.dev_dumps or 0, state.flags[scope][1]))
    return replace(c, notes=(*c.notes, "GMGN: " + ", ".join(notes)))


async def enrich_gmgn(client: httpx.AsyncClient, candidate: Candidate) -> Candidate:
    """Join GMGN observations and verify the prior launches independently."""
    if (candidate.source != "live" or not _address(candidate.mint)
            or not isinstance(candidate.creator, str)
            or type(candidate.observed_at) not in (int, float)
            or _configuration()[0] == "off"):
        return candidate
    if not 0 <= time.time() - candidate.observed_at <= MAX_AGE:
        return candidate
    started = time.monotonic()
    result = await gmgn_lookup(client, candidate.mint, creator=candidate.creator, pool=candidate.pair)
    c = _apply(client, candidate, result)
    if result["coverage"]["creator"] != "matched" or not result["prior_mints"]:
        return c
    try:
        from data.creator import verify_history
        async with asyncio.timeout(max(0, _TOTAL_SECONDS - (time.monotonic() - started))):
            verified = await verify_history(client, c, result["prior_mints"],
                                            complete=result["complete_list"])
        # The independent verifier may add evidence but cannot erase a flag.
        if verified.mint != c.mint or verified.creator != c.creator:
            raise ValueError("creator mismatch")
        updates = {}
        for key in ("dev_rugs", "dev_dumps"):
            prior, current = getattr(c, key), _count(getattr(verified, key))
            if current is not None and (current or result["complete_list"]):
                updates[key] = max(current, prior or 0)
        return replace(c, notes=verified.notes, dev_status=verified.dev_status,
                       dev_at=verified.dev_at, dev_prior_launches=verified.dev_prior_launches,
                       **updates)
    except Exception:
        return replace(c, notes=(*c.notes, "GMGN: independent history unavailable"))
