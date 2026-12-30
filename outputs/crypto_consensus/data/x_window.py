"""One short-lived, fully received Weir window per scanner. No Telegram cache."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from os import getenv
from time import monotonic, time
from weakref import WeakKeyDictionary, ref

from agents.common import fresh
from core.models import APPROVALS, MAX_AGE, VETOES
from data.social import _Sample, _collect
from data.tg_stream import _tag

_KEEP = 75  # use the original source timestamps, including the index delay


@dataclass(frozen=True, slots=True, repr=False)
class _Window:
    scope: str
    created: float
    tick: float
    sample: _Sample
    revisit: tuple[float, float] | None = None


_WINDOWS = WeakKeyDictionary()


def _source(c, *, quoted=True) -> str:
    from data import weir

    try:
        source = weir._configuration()
        limit = weir._daily_limit()
    except weir.WeirUnavailable:
        return ""
    if (not c.mint or not c.pair or c.source != "live" or not weir.valid_weir_key(source)
            or (quoted and (c.quote_mint_in_scope != c.mint or c.quote_pool != c.pair))):
        return ""
    # Fingerprints are process-local. Never retain keys, post text or IDs.
    return _tag("x-source", "\0".join((
        source, str(limit), c.mint, c.pair, c.dex_id, c.quote_mint,
        getenv("PIP_GUEST_GENERATION", ""))))


def _expire(weak, tick):
    client = weak()
    if client is None:
        return
    current = _WINDOWS.get(client)
    if current is not None and current.tick == tick:
        _WINDOWS.pop(client, None)


def clear(client):
    if client is not None:
        try:
            _WINDOWS.pop(client, None)
        except TypeError:
            pass  # A caller without a weak-referenceable client has no window.


def _usable(old, end):
    elapsed, ticks = time() - old.created, monotonic() - old.tick
    return (0 <= elapsed <= _KEEP and 0 <= ticks <= _KEEP and abs(elapsed - ticks) <= 3
            and 0 <= end - old.sample.end <= _KEEP + 15)


def matching_window(client, c, now: float) -> bool:
    """Prefer live evidence over a blocked lookup when two scores tie.

    Scheduling only. Neither the social comparison nor a ballot is cached.
    Read the same source and the original timestamps again in collect().
    """
    from agents.proof import social_complete
    from data.social import _source_fields

    if client is None:
        return False
    try:
        old = _WINDOWS.get(client)
        if (old is None or old.sample.error or not old.sample.posts
                or old.scope != _source(c) or not _usable(old, int(now))):
            return False
        fields = _source_fields("x", old.sample)
        return (social_complete(replace(c, **fields), now, "x")
                and fields["x_independent"] >= 10
                and fields["x_velocity_pct"] >= 25
                and fields["x_bot_pct"] <= 25)
    except (AttributeError, TypeError, ValueError, ArithmeticError):
        return False


def mark_near_miss(client, c, decision):
    """A real nine including a fresh X YES can merit one new inspection."""
    if (decision.yes != APPROVALS - 1 or decision.approved or decision.vetoes or decision.faults
            or "X window reused" in c.notes or not c.quote_full or c.dev_rugs or c.dev_dumps
            or not fresh(c.x_at, time(), MAX_AGE) or not fresh(c.observed_at, time(), MAX_AGE)):
        return
    positive = {v["agent"] for v in decision.votes if v["vote"] == "YES"}
    if not (VETOES | {"POSITION_SIZER", "SNIPER_EXEC", "X_SENTIMENT"}) <= positive:
        return
    item = _WINDOWS.get(client)
    if item and item.scope == _source(c) and _usable(item, int(time())):
        _WINDOWS[client] = replace(item, revisit=(c.observed_at, c.x_at))


def take_revisit(client, candidates, now):
    """One chance at the next slot. Never add a candidate or replay a market signal."""
    item = _WINDOWS.get(client)
    if not item or not item.revisit:
        return ()
    _WINDOWS[client] = replace(item, revisit=None)
    observed, latest = item.revisit
    if not _usable(item, int(now)) or not fresh(latest, now, MAX_AGE):
        return ()
    for c in candidates:
        if (fresh(c.observed_at, now, MAX_AGE) and c.observed_at > observed
                and item.scope == _source(c, quoted=False)):
            return ((c.mint, c.pair),)
    return ()


async def collect(client, c, end, reader):
    """Reuse only an exact, configuration-bound complete sample for an eligible scan.

    The caller still checks a new two-way route and the workers still vote.
    Each Telegram read and copy comparison runs again. Reuse cannot update
    the end, authorship, baseline, newest post, or freshness of the X data.
    """
    scope = _source(c)
    if not scope:
        clear(client)
        return _Sample(end, error="Weir off"), False
    try:
        weak = ref(client)
        old = _WINDOWS.get(client)
    except TypeError:
        return _Sample(end, error="Weir off"), False
    if old and scope != old.scope:
        clear(client)
        old = None
    if old is not None:
        if _usable(old, end):
            return old.sample, True
        clear(client)
    sample = await _collect(client, "X", c.mint, "reader", end, reader)
    if sample.error or not sample.posts:
        return sample, False
    if scope != _source(c):
        clear(client)
        return _Sample(end, error="Weir off"), False
    anonymous = tuple(replace(p, author=_tag("x-author", p.author), event=_tag("x-event", p.event))
                      for p in sample.posts)
    started = monotonic()
    item = _Window(scope, time(), started, replace(sample, posts=anonymous))
    _WINDOWS[client] = item
    asyncio.get_running_loop().call_later(_KEEP, _expire, weak, started)
    return item.sample, False
