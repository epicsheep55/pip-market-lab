"""No-invite Telegram growth experiment. Public counts only, never a ballot.

Count growth measures changes in a listed audience, not conversations or unique
people. Each pool needs its own sustained time series. The market column is
independent corroboration, taken only from the already completed market checks.
No scores, searches, subscriptions, ranking feedback or disk persistence.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field
from itertools import islice
from weakref import WeakKeyDictionary

from solders.pubkey import Pubkey

from agents.common import fresh, number
from agents.market import volume_signal
from agents.proof import count, recent_sale, volume_complete
from core.models import Candidate, MAX_AGE
from data import tg_public, tg_stream as tg
from data.public_links import token_links

_STATES = WeakKeyDictionary()
_BACKGROUND = 4
_LEASE = 900
_WINDOW = 600
_MIN_SAMPLES = 8
_TIMEOUT = 3.5
_MAX_TRACKS = 24
_SUMMARY = re.compile(r"(0|[1-9][0-9]?) tracking · (0|[1-9][0-9]?) measured · "
                      r"(0|[1-9][0-9]?) rising · (0|[1-9][0-9]?) flagged")
_DETAIL = re.compile(
    r"(?:Group|Channel) · (?:[0-9]/10 min|Sparse readings|Spike risk|Reversal risk|Small baseline|"
    r"Flat|Falling -[1-9][0-9]{0,7}|(?:Rising|Mixed) \+[1-9][0-9]{0,7})"
    r" · (?:buying confirmed|buy activity|flow mixed|flow missing|churn elevated|no recent sale)"
)
_ISSUES = frozenset({"No public link", "Fresh pool needed", "Waiting for sample", "Count unavailable",
                     "Rate limited", "Shared audience", "Listing changed"})


def safe_summary(value: object) -> str:
    if type(value) is str and (m := _SUMMARY.fullmatch(value)):
        total, ready, rising, flagged = map(int, m.groups())
        if rising <= ready <= total <= _MAX_TRACKS and rising + flagged <= total:
            return value
    return ""


def safe_detail(value: object) -> str:
    return value if type(value) is str and (value in _ISSUES or _DETAIL.fullmatch(value)) else ""


def _profile() -> str:
    if os.getenv("ENABLE_TELEGRAM_PUBLIC", "").strip().lower() != "true":
        return ""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        tg._identity(token)
    except tg.TelegramUnavailable:
        return ""
    flags = ("PIP_GUEST_GENERATION", "ENABLE_TELEGRAM_MEMBER", "ENABLE_TELEGRAM_DIRECT", "ENABLE_TELEGRAM_GUEST",
             "ENABLE_TELEGRAM_BOT", "TELEGRAM_CONSENT_CONFIRMED", "TELEGRAM_CHAT_IDS")
    return tg._tag("growth-profile", "\0".join([token, *(os.getenv(k, "") for k in flags)]))


def _valid_key(value) -> bool:
    if type(value) is not str or not tg._MINT.fullmatch(value):
        return False
    try:
        return str(Pubkey.from_string(value)) == value
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class _Listing:
    asset: str
    pool: str
    handle: str


def _pair(mint, pair, venue, quote) -> tuple[str, str]:
    return tg._tag("growth-mint", mint), tg._tag("growth-pool", "\0".join((pair, venue, quote)))


def _listing(c: Candidate, now: float) -> _Listing | None:
    if (not isinstance(c, Candidate) or c.source != "live"
            or not fresh(c.observed_at, now, MAX_AGE)
            or c.mint == c.pair or not _valid_key(c.mint) or not _valid_key(c.pair)):
        return None
    url = token_links([{"type": "telegram", "url": c.tg_link}])["tg_link"]
    handle = tg_public._handle(url)
    if not handle or url != c.tg_link:
        return None
    return _Listing(*_pair(c.mint, c.pair, c.dex_id, c.quote_mint),
                    tg._tag("growth-link", handle))


def _market(c: Candidate, now: float) -> str:
    if not fresh(c.flow_at, now, MAX_AGE) or not number(c.wash_pct, 0, 100):
        return "flow missing"
    if c.wash_pct > 25:
        return "churn elevated"
    if not recent_sale(c, now):
        return "no recent sale"
    if volume_complete(c, now):
        return "buying confirmed" if volume_signal(c) else "flow mixed"
    # Report partially observed buying separately from a confirmed volume surge.
    if count(c.flow_wallets, 10) and number(c.buy_share_pct, 52, 90):
        return "buy activity"
    return "flow missing"


@dataclass(slots=True)
class _Series:
    identity: str
    kind: str
    started: float
    points: deque = field(default_factory=lambda: deque(maxlen=16))

    def measure(self) -> tuple[str, bool]:
        """Use actual intervals. No interpolation or synthetic samples."""
        end = self.points[-1][0]
        # Allow up to one sampling gap of drift. At a 50s scan cadence, a 60s
        # cache yields one independent observation every 100s. Seven intervals
        # can still be measured without inventing intermediate observations.
        start = self.points[0][0]
        for i, (tick, _) in enumerate(reversed(self.points), 1):
            if end - tick > _WINDOW + MAX_AGE:
                break
            start = tick
            if i >= _MIN_SAMPLES and end - tick >= _WINDOW:
                break
        points = [(tick, n) for tick, n in self.points if tick >= start]
        elapsed = end - start
        midpoint = (start + end) / 2
        mid = min(range(len(points)), key=lambda i: abs(points[i][0] - midpoint))
        measured = (elapsed >= _WINDOW and len(points) >= _MIN_SAMPLES
                    and 2 <= mid <= len(points) - 3 and abs(points[mid][0] - midpoint) <= 60)
        values = [n for _, n in points]
        gains = [b - a for a, b in zip(values, values[1:])]
        base, last = values[0], values[-1]
        change = last - base
        peak = max(values)
        # Suspicion flags indicate concentration or abrupt reversals, never proof.
        if peak - base >= max(5, .01 * base) and 2 * (peak - last) >= peak - base:
            return "Reversal risk", measured
        up = sum(max(0, d) for d in gains)
        if (abs(change) >= 10**8
                or any(d >= max(10, .10 * n) for d, n in zip(gains, values))
                or (up >= 5 and 4 * max(gains) >= 3 * up)):
            return "Spike risk", measured
        if not measured:
            if elapsed >= _WINDOW:
                return "Sparse readings", False
            return f"{min(9, int(elapsed / 60))}/10 min", False
        if base < 50:
            return "Small baseline", True
        if change == 0:
            return "Flat", True
        if change < 0:
            return f"Falling {change}", True
        # Both halves need repeated additions and a positive net change.
        sustained = (base < values[mid] < last and change * _WINDOW / elapsed >= max(5, .01 * base)
                     and all(sum(d > 0 for d in part) >= 2 for part in (gains[:mid], gains[mid:])))
        return f"{'Rising' if sustained else 'Mixed'} +{change}", True


@dataclass(slots=True)
class _Watch:
    profile: str
    wall: float
    tick: float
    series: dict[_Listing, _Series] = field(default_factory=dict)
    checked: dict[_Listing, float] = field(default_factory=dict)
    shown: dict[_Listing, str] = field(default_factory=dict)
    # Hashed chat and mint pairs only. Detect a single audience being reused
    # on different scans, even if the first mint has left the shortlist.
    seen: dict[tuple[str, str], float] = field(default_factory=dict)
    cohort: tuple[_Listing, ...] = ()
    rotated: float = -1e9
    busy: bool = False

    def current(self, now, tick) -> bool:
        return (0 <= now - self.wall <= MAX_AGE and 0 <= tick - self.tick <= MAX_AGE
                and abs((now - self.wall) - (tick - self.tick)) <= 10)

    def select(self, candidates, pool, resting=()):
        """Fresh exact pool bindings only. Keep three slots warm and rotate a fourth."""
        links, wanted, invalid = {}, set(), set()
        by_mint, by_name = {}, {}
        for foreground, source, limit in ((True, candidates, 6), (False, pool, 128)):
            for c in islice(source, limit):
                key = _listing(c, self.wall)
                if key is None:
                    if foreground and isinstance(c, Candidate) and _valid_key(c.mint):
                        invalid.add(tg._tag("growth-mint", c.mint))
                    continue
                if by_mint.setdefault(key.asset, key) != key:
                    invalid.add(key.asset)
                by_name.setdefault(key.handle, set()).add(key.asset)
                links[key] = c.tg_link
                if foreground:
                    wanted.add(key)
        self.shown.clear()
        for key in list(links):
            if key.asset in invalid or len(by_name[key.handle]) > 1:
                if key in wanted:
                    self.shown[key] = "Listing changed" if key.asset in invalid else "Shared audience"
                del links[key]
        # Scheduled rotation may skip a price request. An idle series is
        # neither polled nor displayed. Only a new matching listing and a new
        # count can advance it. Disappearing links on actual reads still reset.
        idle = {_pair(*ids) for ids in islice(resting, 90)}
        dormant = {k for k in self.series if (k.asset, k.pool) in idle
                   and k.asset not in by_mint and k.asset not in invalid and k.handle not in by_name}
        self.series = {k: v for k, v in self.series.items() if (k in links or k in dormant)
                       and 0 <= self.tick - v.points[-1][0] <= MAX_AGE}
        self.checked = {k: t for k, t in self.checked.items() if k in links or k in self.series}
        if self.tick - self.rotated >= 60:
            others = [k for k in links if k not in wanted]
            sticky = [k for k in self.series if k not in wanted
                      and self.tick - self.series[k].started < _LEASE]
            sticky.sort(key=lambda k: (self.series[k].kind != "Group", self.series[k].started))
            next_up = sticky[:_BACKGROUND - 1]
            rest = sorted((k for k in others if k not in next_up),
                          key=lambda k: self.checked.get(k, -1))
            self.cohort = tuple((next_up + rest)[:_BACKGROUND])
            self.rotated = self.tick
        selected = {k: url for k, url in links.items() if k in wanted or k in self.cohort}
        for k in selected:
            self.checked[k] = self.tick
        return selected

    def apply(self, key, result, now):
        reading, status = result
        if reading is None:
            self.series.pop(key, None)
            self.shown[key] = "Rate limited" if status == "bot rate limited" else "Count unavailable"
            return
        old = self.series.get(key)
        if old and (old.identity != reading.identity or old.kind != reading.kind):
            self.series.pop(key)
            self.shown[key] = "Listing changed"
            return
        if not 0 <= now - reading.tick <= MAX_AGE or (old is None and reading.tick < self.tick):
            self.shown[key] = "Waiting for sample"
            return
        self.seen[reading.identity, key.asset] = reading.tick
        if old is None or not 0 <= reading.tick - old.points[-1][0] <= MAX_AGE:
            self.series[key] = old = _Series(reading.identity, reading.kind, reading.tick)
        if not old.points or reading.tick > old.points[-1][0]:
            old.points.append((reading.tick, reading.count))
        self.shown[key] = ""

    async def read(self, candidates, pool, resting=()):
        selected = self.select(candidates, pool, resting)
        slots = asyncio.Semaphore(3)

        async def collect(key, link):
            try:
                async with slots:
                    if self.profile != _profile():
                        return
                    result = await tg_public.observation(link)
            except Exception:
                result = (None, "unavailable")
            self.apply(key, result, time.monotonic())

        try:
            async with asyncio.timeout(_TIMEOUT):
                await asyncio.gather(*(collect(k, url) for k, url in selected.items()))
        except TimeoutError:
            for k in selected:
                if k not in self.shown:
                    self.series.pop(k, None)
                    self.shown[k] = "Count unavailable"
        # A renamed group or a shared audience cannot corroborate multiple mints.
        identities = {}
        tick = time.monotonic()
        latest = sorted(self.seen.items(), key=lambda item: item[1])[-512:]
        self.seen = {pair: at for pair, at in latest if 0 <= tick - at <= _WINDOW}
        for chat, asset in self.seen:
            identities.setdefault(chat, set()).add(asset)
        for k, track in list(self.series.items()):
            if identities.get(track.identity) != {k.asset}:
                self.series.pop(k)
                if k in self.shown:
                    self.shown[k] = "Shared audience"
        if len(self.series) > _MAX_TRACKS:
            evict = sorted(self.series, key=lambda k: (k in self.shown, self.series[k].points[-1][0]))
            for k in evict[:-_MAX_TRACKS]:
                self.series.pop(k)


def disconnect(client) -> None:
    try:
        _STATES.pop(client, None)
    except TypeError:
        pass


async def observe(client, candidates, pool=(), *, resting=()) -> None:
    """Bound transient state to one scanner and opt-in. Never touch a wallet."""
    try:
        profile = _profile()
        if not profile:
            disconnect(client)
            return
        now, tick = time.time(), time.monotonic()
        state = _STATES.get(client)
        if state is None or state.profile != profile or not state.current(now, tick):
            _STATES[client] = state = _Watch(profile, now, tick)
        if state.busy:
            return
        state.wall, state.tick, state.busy = now, tick, True
        try:
            await state.read(candidates, pool, resting)
            if _profile() != profile and _STATES.get(client) is state:
                disconnect(client)
        finally:
            state.busy = False
    except asyncio.CancelledError:
        disconnect(client)
        raise
    except Exception:
        disconnect(client)


def report(client, tokens) -> tuple[dict[str, str], list[str]]:
    """Return display strings only. No growth signal can replace a consented post."""
    tokens = tuple(tokens)
    try:
        profile = _profile()
        if not profile:
            disconnect(client)
            return {}, [""] * len(tokens)
        now, tick = time.time(), time.monotonic()
        state = _STATES.get(client)
        if state and (profile != state.profile or not state.current(now, tick)):
            disconnect(client)
            state = None
        if state is None or state.busy:
            return {}, ["Waiting for sample"] * len(tokens)
        total = ready = rising = flagged = 0
        labels = {}
        for key, issue in state.shown.items():
            if issue:
                labels[key] = issue
                if issue == "Shared audience":
                    flagged += 1
                    total += 1
                continue
            track = state.series.get(key)
            if not track or not 0 <= tick - track.points[-1][0] <= MAX_AGE:
                continue
            trend, measured = track.measure()
            labels[key] = f"{track.kind} · {trend}"
            total += 1
            ready += measured
            rising += trend.startswith("Rising ")
            flagged += trend in ("Spike risk", "Reversal risk")
        summary = f"{total} tracking · {ready} measured · {rising} rising · {flagged} flagged"
        details = []
        for token in tokens:
            key = _listing(token, now)
            if key is None:
                detail = "No public link" if not getattr(token, "tg_link", "") else "Fresh pool needed"
            else:
                detail = labels.get(key, "Waiting for sample")
                if detail not in _ISSUES:
                    detail += " · " + _market(token, now)
            details.append(safe_detail(detail))
        return {"Telegram growth": safe_summary(summary)}, details
    except Exception:
        return {}, ["Count unavailable"] * len(tokens)
