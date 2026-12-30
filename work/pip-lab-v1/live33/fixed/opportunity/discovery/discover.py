"""Isolated public discovery proposal. The operator owns the one client and its clock.

Use await discover(client, position, seen) with one fresh seen={} for positions
1..12. No independent sessions, retries, social, balances or execution. The
caller controls cadence and may stop at any time. Do not persist seen.
"""
import asyncio
from collections import Counter
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime
import time

from data import feeds as f, gecko_window

_TAG = ContextVar("discovery_source")
_GOOD = {"ok", "cached", "deferred", "empty", "idle"}
_REFUSED = {"HTTP 401", "HTTP 403", "HTTP 418", "HTTP 429", "HTTP 451"}


def _code(status):
    if status in ("ValueError", "JSONDecodeError", "UnicodeDecodeError", "RecursionError", "TypeError"):
        return "malformed"
    if status.startswith("HTTP ") and status[5:].isdigit():
        return "http_" + status[5:]
    if status in {"OK", "deferred", "cooldown", "idle", "stale", "malformed", "oversized",
                  "blocked"}:
        return status.lower()
    return "timeout" if "Timeout" in status else "unavailable"


def _identity(c):
    return (c.mint not in f.SKIP and c.pair not in f.SKIP and bool(c.dex_id)
            and len({c.mint, c.pair, c.quote_mint}) == 3
            and all(f.mint_address(v) for v in (c.mint, c.pair, c.quote_mint)))


def _gecko_quality(rows, launches):
    """Tell a legitimately young or aged-out listing from a malformed one."""
    from data.discovery import PAGE
    for row in rows[:PAGE]:
        try:
            base = row["relationships"]["base_token"]["data"]
            if (row["type"] != "pool" or not row["id"].startswith("solana_")
                    or base["type"] != "token" or not base["id"].startswith("solana_")
                    or not f.mint_address(base["id"][7:])):
                return "identity_unknown"
            if launches:
                stamp = datetime.fromisoformat(row["attributes"]["pool_created_at"])
                if stamp.tzinfo is None or stamp.timestamp() > time.time():
                    return "malformed"
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
            return "malformed"
    return "ok"


class _Run:
    # Reuse only these unbound public reader methods. MarketFeeds.__init__
    # would make a second HTTP client, and scan() would launch other readers.
    _discover = f.MarketFeeds._discover
    _gecko = f.MarketFeeds._gecko
    _quotes = f.MarketFeeds._quotes
    _watch_due = f.MarketFeeds._watch_due
    _watch_quotes = f.MarketFeeds._watch_quotes

    def __init__(self, client):
        self.client = client
        self.position = 0
        self.busy = self.denied = False
        self.funded_search = False
        self.cooldown = {}
        self.launches = f.LaunchQueue()
        self._trending_ids = ()
        self._trending_partial = False
        self._trending_at = self._trending_until = 0.
        self._watched, self._watch_poll = {}, None
        self.reviewed, self.identities, self.history = {}, {}, {}
        gecko_window.enable(client)

    async def _fetch(self, url, max_age=f.MAX_AGE):
        tag = _TAG.get()
        if self.stop:
            self.health[tag] = "blocked"
            return None, None, "blocked"
        payload, stamp, status = await f.MarketFeeds._fetch(self, url, max_age)
        if status != "cooldown":
            self.health["reads"] += 1
        if status in _REFUSED:
            self.stop = True
            if status in {"HTTP 401", "HTTP 403", "HTTP 451"}:
                self.denied = True
        code = _code(status)
        if status == "OK":
            listing = tag in ("new_pools", "trending_pools")
            rows = f._map(payload).get("data") if listing else payload
            if not isinstance(rows, list):
                code = "malformed"
            elif not rows:
                code = "empty"
            elif tag in ("profiles", "boosts"):
                if any(type(row) is not dict or type(row.get("chainId")) is not str
                       or not row["chainId"].strip()
                       or (row["chainId"] == "solana" and not f.mint_address(row.get("tokenAddress")))
                       for row in rows):
                    code = "identity_unknown"
            elif listing:
                code = _gecko_quality(rows, tag == "new_pools")
        self.health[tag] = code
        return payload, stamp, status

    async def read(self, tag, call, *args):
        scope = _TAG.set(tag)
        try:
            rows, status = await call(*args)
        finally:
            _TAG.reset(scope)
        code = self.health.setdefault(tag, "cached" if "cached" in status else _code(status))
        if tag == "trending_pools":
            # Retain a partial page's quality until those IDs have expired.
            # Fresh DEX quotes cannot repair omissions in the discovery page.
            if code == "cached":
                if self._trending_partial:
                    self.health[tag] = "cached_partial"
            else:
                self._trending_partial = bool(self._trending_ids) and code not in _GOOD
        if tag in ("profiles", "boosts"):
            # Reject noncanonical addresses before sending a path. Truncation
            # has already occurred in the native parser, no backfilling.
            rows = [mint for mint in rows if f.mint_address(mint)]
        if code == "ok" and not rows:
            self.health[tag] = "empty" if tag in self.pages else "identity_unknown"
        if tag not in self.pages and rows and len(rows) != len(args[0]):
            self.health[tag] = "partial"
        return rows

    async def collect(self):
        started = time.time()
        self.stop = self.denied
        self.health = {"reads": 0, "position": self.position}
        self.pages = ("profiles", "boosts", "new_pools", "trending_pools")
        profiles, boosts, new, trending = await asyncio.gather(
            self.read("profiles", self._discover, "profiles"),
            self.read("boosts", self._discover, "boosts"),
            self.read("new_pools", self._gecko, "new_pools"),
            self.read("trending_pools", self._gecko, "trending_pools"))
        # Launches become eligible only at their real age, never by position.
        mints = list(dict.fromkeys(m for m in (*profiles, *boosts, *trending) if m not in f.SKIP))
        mints.extend(self.launches.due(new, f.SKIP.union(mints), time.time()))
        watch = self._watch_due(set(mints), f.SKIP, started)
        groups = [mints[i:i+30] for i in range(0, len(mints), 30)]
        tags = [f"quote_{i+1}" for i in range(len(groups))]
        self.health.update(leads=len(mints), watch_ids=len(watch), watch="idle")
        if watch:
            groups.append(watch)
            tags.append("watch")
            del self.health["watch"]
        chunks = await asyncio.gather(*(self.read(tag, self._quotes, ids)
                                        for tag, ids in zip(tags, groups, strict=True)))
        extra = chunks.pop() if watch else {}
        quotes = {m: c for group in chunks for m, c in group.items()}
        revisited = self._watch_quotes(quotes, extra, f.SKIP, started)
        attempted = set(mints).union(watch)
        omitted = {m: p.identity for m, p in self._watched.items()
                   if m not in attempted and 0 <= time.time() - p.listed_at < f.WATCH_TTL}
        quotes.update(revisited)
        self.health["quotes"] = len(tags)
        self.health["priced"] = len(quotes)
        chosen = self.rank(quotes, omitted)
        failed = (self.stop or self.health["invalid"] or self.health["expired"]
                  or any(self.health[tag] not in _GOOD for tag in (*self.pages, *tags)))
        self.health["selected"] = len(chosen)
        self.health["state"] = (("partial" if failed else "selected") if chosen
                                else ("unknown" if failed else "empty"))
        return chosen, self.health

    def rank(self, quotes, omitted):
        # Match unfunded MarketFeeds.scan without account, history files,
        # social annotations, creator retries or any downstream inspection.
        now = time.time()
        history = {key: rows for key, rows in self.history.items()
                   if key[0] not in quotes and key[0] in self._watched
                   and key[1:] == self._watched[key[0]].identity and rows
                   and 0 <= now - rows[-1][0] <= 100}
        pool = []
        for c in quotes.values():
            if c.source != "live" or not f.fresh(c.observed_at, now, f.MAX_AGE):
                continue
            key = c.mint, c.pair, c.dex_id, c.quote_mint
            series = self.history.get(key, [])
            if series and not 0 <= c.observed_at - series[-1][0] <= 100:
                series = []
            if not series or c.observed_at - series[-1][0] >= 20:
                series.append((c.observed_at, c.price))
            history[key] = [p for p in series[-30:] if p[0] >= c.observed_at - 900]
            pool.append(replace(c, closes=tuple(p for _, p in history[key]),
                                **f.record_volume(self.client, c, now)))
        self.history = history
        offset = (self.position - 1) % max(len(pool), 1)
        ordered = pool[offset:] + pool[:offset]
        usable = [c for c in ordered if c.dex_id in ("raydium", "pumpswap")
                  and c.quote_mint in (f.USDC, f.WSOL)]
        full = usable if len(usable) >= 3 else ordered
        present = omitted | {c.mint: (c.pair, c.dex_id, c.quote_mint) for c in full}
        self.reviewed = {m: p for m, p in self.reviewed.items()
                         if m in present and present[m] == self.identities.get(m, present[m])}
        saved = self.reviewed.copy()
        ranked = f._shortlist(full, 3, self.position, self.reviewed, funded_search=False)
        for m, index in saved.items():
            self.reviewed.setdefault(m, index)
        self.identities = {m: present[m] for m in self.reviewed}
        pairs = Counter(c.pair for c in pool)
        held = {c.mint for c in pool if not _identity(c) or pairs[c.pair] != 1}
        kept = [i for i, c in enumerate(ranked) if not self.stop and c.mint not in held]
        self.health.update(expired=len(quotes)-len(pool), invalid=len(held), ranked=len(ranked),
                           slots=",".join(str(i+1) for i in kept))
        # Never select a fourth candidate to replace a rejected identity.
        return [replace(quotes[ranked[i].mint], closes=ranked[i].closes, x_link="", tg_link="")
                for i in kept]


async def discover(client, position, seen):
    """Single observation. The caller passes a dedicated shared client and opaque state."""
    if type(seen) is not dict or type(position) is not int or not 1 <= position <= 12:
        raise ValueError("Expected a study position from 1 to 12 and one state dictionary")
    if position == 1 and not seen:
        seen["discovery"] = _Run(client)
    run = seen.get("discovery")
    if (type(run) is not _Run or run.client is not client or run.busy
            or run.position + 1 != position):
        raise ValueError("Discovery must use the same client and consecutive scan positions")
    run.position, run.busy = position, True
    try:
        return await run.collect()
    finally:
        run.busy = False
