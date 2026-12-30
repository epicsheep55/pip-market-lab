"""Dedicated Telegram opt-ins. Never post, join or fetch history.

Group mentions require a verified listing. Separately enabled direct opt-ins
require a live mint and do not mix with a group's evidence. No chat identifier, participant, wording,
guest query identifier or bot name is written to the decision journal.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary, WeakValueDictionary

from solders.pubkey import Pubkey

from agents.common import fresh
from core.models import Candidate, MAX_AGE
from data import tg_stream as tg
from data.tg_direct_window import DirectWindow
from data.public_links import token_links
from data.tg_groups import GroupRef, resolve
from data.tg_guest_event import ingest
from data.tg_public import _handle

_SESSIONS = WeakKeyDictionary()
_LOCKS = WeakValueDictionary()
_MAX_GROUPS = 24
_EXTRA = 4
_RECHECK = 300
_LINK_AGE = 900
_STREAM_LAG = 35


def _on(name: str) -> bool:
    return os.getenv(name, "").strip().lower() == "true"


def member_mode() -> bool:
    return _on("ENABLE_TELEGRAM_MEMBER")


def direct_mode() -> bool:
    return member_mode() and _on("ENABLE_TELEGRAM_DIRECT")


def enabled() -> bool:
    return _on("ENABLE_TELEGRAM_GUEST") or member_mode() or _on("ENABLE_TELEGRAM_DIRECT")


def _label() -> str:
    return "Member mode · " if member_mode() else "Guest Mode · "


def _diagnostic(reason: str) -> str:
    return ("member " if member_mode() else "guest ") + reason


def failure_status() -> str:
    return _label() + _diagnostic("poll unavailable")


def _config():
    if (member_mode() == _on("ENABLE_TELEGRAM_GUEST")
            or (_on("ENABLE_TELEGRAM_DIRECT") and not member_mode())
            or not all(_on(k) for k in ("ENABLE_TELEGRAM_PUBLIC", "ENABLE_TELEGRAM_BOT",
                                         "TELEGRAM_CONSENT_CONFIRMED"))
            or _on("ENABLE_TELEGRAM_EXPORT") or os.getenv("TELEGRAM_CHAT_IDS", "").strip()):
        raise tg.TelegramUnavailable(_diagnostic("profile invalid"))
    key = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    uid = tg._identity(key)
    generation = os.getenv("PIP_GUEST_GENERATION", "")
    label = "direct-profile" if direct_mode() else ("member-profile" if member_mode() else "guest-profile")
    return key, uid, tg._tag(label, key + "/" + generation)


def _bot(me, uid: int, hook) -> str:
    if (not isinstance(me, dict) or me.get("is_bot") is not True
            or type(me.get("id")) is not int or me["id"] != uid
            or not isinstance(me.get("username"), str)
            or not re.fullmatch(r"[a-zA-Z0-9_]{5,32}", me["username"])):
        raise tg.TelegramUnavailable("bot identity unverified")
    if not isinstance(hook, dict) or hook.get("url") != "":
        raise tg.TelegramUnavailable("dedicated bot needed")
    if (me.get("can_read_all_group_messages") is not False or me.get("has_main_web_app") is not False
            or me.get("can_connect_to_business") is not False):
        raise tg.TelegramUnavailable(_diagnostic("privacy check failed"))
    if member_mode():
        if me.get("can_join_groups") is not True or me.get("supports_guest_queries") is not False:
            raise tg.TelegramUnavailable("member mode unavailable")
    elif me.get("supports_guest_queries") is not True:
        raise tg.TelegramUnavailable("guest setting unavailable")
    return me["username"].lower()


def _listing(c: Candidate, now: float) -> str | None:
    if (not isinstance(c, Candidate) or c.source != "live"
            or not fresh(c.observed_at, now, MAX_AGE)
            or not isinstance(c.mint, str) or not tg._MINT.fullmatch(c.mint)):
        return None
    try:
        if str(Pubkey.from_string(c.mint)) != c.mint:
            return None
    except ValueError:
        return None
    url = token_links([{"type": "telegram", "url": c.tg_link}])["tg_link"]
    return _handle(url) if url and url == c.tg_link else None


def _group_key(cid: int) -> str:
    return tg._tag("former-group", str(cid))


def _lost_message(update, lost, allowed) -> bool:
    """Check only the envelope. Never parse an unverified group's text."""
    if not lost:
        return False
    message = update.get("message")
    chat = message.get("chat") if isinstance(message, dict) else None
    cid = chat.get("id") if isinstance(chat, dict) else None
    if type(cid) is not int or cid >= 0 or "text" not in message or _group_key(cid) not in lost:
        return False
    name = chat.get("username")
    return not (isinstance(name, str) and any(ref.chat_id == cid and ref.handle == name.lower()
                                              for ref in allowed.values()))


@dataclass(slots=True)
class _Binding:
    ref: GroupRef
    start: int
    checked: int
    seen: int


@dataclass
class _Stream:
    fingerprint: str
    member: bool = False
    bot: str = ""
    offset: int = 0
    first: int = 0
    through: int = 0
    tick: float = 0.
    retry: float = 0.
    error: str = ""
    verified: dict[str, _Binding] = field(default_factory=dict)
    current: dict[str, str] = field(default_factory=dict)
    events: dict = field(default_factory=dict, repr=False)
    withdrawals: tg.Withdrawals = field(default_factory=tg.Withdrawals, repr=False)
    lost_groups: dict[str, int] = field(default_factory=dict, repr=False)
    tried: dict[str, int] = field(default_factory=dict)
    enrolled: set[str] = field(default_factory=set)
    direct: DirectWindow | None = field(default=None, repr=False)

    def reset(self, issue: str = ""):
        self.error = issue
        self.first = self.through = 0
        self.verified.clear()
        self.current.clear()
        self.events.clear()
        self.withdrawals.clear()
        self.lost_groups.clear()
        self.tried.clear()
        self.enrolled.clear()
        if self.direct is not None:
            self.direct.clear()

    def expire(self, tick):
        if self.tick == tick:
            self.reset("bot coverage gap")

    def drop(self, mint):
        self.verified.pop(mint, None)
        self.unenroll(mint)

    def unenroll(self, mint):
        self.enrolled.discard(mint)
        for k in [k for k, row in self.events.items() if row["mint"] == mint]:
            self.events.pop(k)

    def public(self) -> dict[str, str]:
        refs = {v.ref.chat_id for v in self.verified.values()}
        linked = {v.ref.chat_id for v in self.verified.values()
                  if v.ref.chat_id != v.ref.listing_id}
        minutes = min(10, max(0, (self.through - self.first) // 60))
        status = self.error or ("bot queue overloaded" if self.withdrawals.overflow else
                                f"warming up ({minutes}/10 min)" if minutes < 10
                                else "receiving opt-ins")
        total = sum(self.through - tg._WINDOW <= e["posted_at"] < self.through
                    for e in self.events.values())
        if self.member:
            enrolled = {self.verified[m].ref.chat_id for m in self.enrolled if m in self.verified}
            connections = f"{len(enrolled)} enrolled"
            if not enrolled and not self.error and not self.withdrawals.overflow and self.direct is None:
                status = "waiting for group access"
        else:
            connections = f"{len(linked)} linked"
        fields = {"Telegram stream": ("Member mode · " if self.member else "Guest Mode · ") + status,
                  "Telegram groups": f"{len(refs)} verified discussions · {connections}",
                  "Telegram opt-ins": f"{total} accepted in 10 min"}
        if self.direct is not None and not self.error:
            fields["Telegram direct"] = self.direct.summary(self.through)
        return fields

    async def discover(self, transport, key, candidates, pool, now) -> set[str]:
        """Bound rotation, no join, no direct messages. Recheck each actual ballot."""
        self.current.clear()
        wanted, extra, ambiguous = {}, {}, set()
        observed = time.time()
        for c in tuple(candidates)[:6]:
            name = _listing(c, observed)
            if not name:
                self.current[c.mint] = ("No public Telegram link" if not c.tg_link
                                        else "No verified public discussion")
                self.drop(c.mint)
                ambiguous.add(c.mint)
            elif wanted.setdefault(c.mint, name) != name:
                ambiguous.add(c.mint)
        for c in tuple(pool)[:128]:
            if not (name := _listing(c, observed)):
                continue
            if wanted.get(c.mint, name) != name or extra.setdefault(c.mint, name) != name:
                ambiguous.add(c.mint)
        for mint in ambiguous:
            self.drop(mint)
            extra.pop(mint, None)
            if wanted.pop(mint, None):
                self.current[mint] = "No verified public discussion"
        listings = {**extra, **wanted}
        self.tried = {k: t for k, t in self.tried.items() if k in listings and 0 <= now - t <= 1800}
        for mint, b in list(self.verified.items()):
            if (not 0 <= now - b.seen <= _LINK_AGE or not 0 <= now - b.checked <= _RECHECK
                    or listings.get(mint, b.ref.listing) != b.ref.listing):
                self.drop(mint)
            elif mint in listings:
                b.seen = now
        # Preserve time-separated coverage for discussions, and include fresh
        # listings in case the next token to be selected has not yet been seen.
        remaining = [m for m in extra if m not in wanted]
        upcoming = [m for m in remaining if m in self.verified
                    and now - self.verified[m].checked >= _RECHECK - 120]
        active = {event["mint"] for event in self.events.values()}
        upcoming.sort(key=lambda m: (m not in active, self.verified[m].checked))
        recent = [m for m in remaining if m not in self.verified
                  and now - self.tried.get(m, 0) >= _RECHECK]
        recent.sort(key=lambda m: self.tried.get(m, 0))
        # Leave at least one slot for discovery even with a full recheck queue.
        selected = list(wanted) + (recent[:1] + upcoming + recent[1:])[:_EXTRA]
        # One lookup per handle even if several mints reference the same group.
        names = list(dict.fromkeys(listings[m] for m in selected))
        async def lookup(name):
            try:
                async with asyncio.timeout(3.0):
                    return await resolve(transport, key, name)
            except tg.TelegramUnavailable as exc:
                return exc
            except Exception:
                return None
        results = dict(zip(names, await asyncio.gather(*(lookup(name) for name in names))))
        for mint in selected:
            name = listings[mint]
            self.tried[mint] = now
            ref = results[name]
            if not isinstance(ref, GroupRef):
                self.drop(mint)
                if mint in wanted:
                    self.current[mint] = ("Public group unavailable" if isinstance(ref, tg.TelegramUnavailable)
                                          else "No verified public discussion")
                continue
            old = self.verified.get(mint)
            if not old or old.ref != ref:
                self.drop(mint)
                if len(self.verified) >= _MAX_GROUPS:
                    # A quiet enrolled group is building its ten-minute sample.
                    # Prefer replacing a non-member. Optional background leads
                    # cannot evict a member when every slot is enrolled.
                    drop = min((m for m in self.verified if m not in wanted),
                               key=lambda m: (m in self.enrolled, m in active, self.verified[m].checked))
                    if drop in self.enrolled and mint not in wanted:
                        continue
                    self.drop(drop)
                self.verified[mint] = _Binding(ref, max(now, int(time.time())), now, now)
            else:
                old.checked = old.seen = now
            if mint in wanted:
                self.current[mint] = ""
        # A second poll in the same wall-clock second still needs a fresh
        # reciprocal group check. Only reuse this exact discovery pass.
        return set(selected).intersection(self.verified)

    async def check_memberships(self, transport, key, uid, now, checked: set[str]):
        """Check only this bot. An admin, a restricted bot or a stale link never qualifies."""
        from data.tg_membership import membership_status

        # Check every current vote, newly resolved listing and enrolled discussion.
        # Non-members in the background have no access and need no extra requests.
        targets = {m: b.ref for m, b in self.verified.items()
                   if m in checked or m in self.enrolled}
        resolved = {targets[m] for m in checked}
        memberships = await membership_status(transport, key, uid, targets.values(), resolved)
        for mint, ref in targets.items():
            result = memberships.get(ref, "Group membership unverified")
            if result:
                self.unenroll(mint)
                if mint in self.current:
                    self.current[mint] = result
                continue
            # membership_status also re-resolved background groups. That
            # renews the Telegram check only, never the market listing's
            # last-seen time, the sample start or eligibility for a ballot.
            self.verified[mint].checked = now
            if mint not in self.enrolled:
                # Discard any updates from before the first confirmed membership.
                self.enrolled.add(mint)
                self.verified[mint].start = max(now, int(time.time()))
        if not self.enrolled and self.direct is None:
            self.first = self.through = 0
            self.events.clear()

    def membership_change(self, update: dict):
        """Invalidate the full window for a changed chat, even if the bot was re-added."""
        msg = update["my_chat_member"]
        chat = msg.get("chat") if isinstance(msg, dict) else None
        cid = chat.get("id") if isinstance(chat, dict) else None
        if type(cid) is not int:
            raise tg.TelegramUnavailable("bot membership changed")
        for mint in tuple(self.enrolled):
            if self.verified[mint].ref.chat_id == cid:
                self.unenroll(mint)
                if mint in self.current:
                    self.current[mint] = "Group membership unverified"

    def _enrollment(self):
        return {(_group_key(self.verified[m].ref.chat_id), tg._tag("public-handle", self.verified[m].ref.handle))
                for m in self.enrolled}

    def _watch_losses(self, previous, start):
        # Older commands may arrive after the membership-change poll. Keep
        # only keyed chat tags and their expiry, never inspect their content.
        for group, _ in previous - self._enrollment():
            self.lost_groups[group] = start
        if len(self.lost_groups) > tg._MAX_EVENTS:
            raise tg.TelegramUnavailable("bot queue overloaded")

    async def poll(self, transport, key, *, previous_groups=frozenset()):
        start = int(time.time())
        self.withdrawals.prune(start - tg._WINDOW)
        self.lost_groups = {k: t for k, t in self.lost_groups.items() if t >= start - tg._WINDOW}
        if self.through and not 0 <= start - self.through <= tg._GAP:
            self.reset("bot coverage gap")
            self.first = start
        if self.member and not self.enrolled and self.direct is None:
            self.lost_groups.clear()
            return
        allowed = {m: v.ref for m, v in self.verified.items() if not self.member or m in self.enrolled}
        self._watch_losses(previous_groups, start)
        kinds = ["message", "edited_message", "my_chat_member"] if self.member else ["guest_message"]
        self.events = {k: v for k, v in self.events.items()
                       if v["mint"] in allowed and start - tg._WINDOW <= v["posted_at"] <= start}
        for _ in range(tg._MAX_PAGES):
            batch = await tg._api(transport, key, "getUpdates", offset=self.offset,
                                  limit=100, timeout=0, allowed_updates=kinds)
            if not isinstance(batch, list) or len(batch) > 100:
                raise tg.TelegramUnavailable("bot read incomplete")
            end = int(time.time())
            if not 0 <= end - start <= 7:
                raise tg.TelegramUnavailable("bot coverage gap")
            for update in batch:
                seq = update.get("update_id") if isinstance(update, dict) else None
                if type(seq) is not int or not self.offset <= seq < 2**63 - 1:
                    raise tg.TelegramUnavailable("bot coverage gap")
                expected, self.offset = self.offset, seq + 1
                if expected and seq != expected:
                    raise tg.TelegramUnavailable("bot coverage gap")
                if not self.member:
                    ingest(self.events, update, allowed, self.bot, self.first, end,
                           coverage_end=start, withdrawals=self.withdrawals)
                elif "my_chat_member" in update:
                    prior = self._enrollment()
                    self.membership_change(update)
                    if self.enrolled or self.direct is not None:
                        self._watch_losses(prior, start)
                    allowed = {m: ref for m, ref in allowed.items() if m in self.enrolled}
                else:
                    if _lost_message(update, self.lost_groups, allowed):
                        # An unread message from a just-removed group may
                        # withdraw participation across the remaining sources.
                        # Carry only an anonymous cutoff through the reset.
                        self.withdrawals.overflow = max(self.withdrawals.overflow, end)
                        raise tg.TelegramUnavailable("bot membership changed")
                    from data.tg_guest_event import ingest_member
                    ingest_member(self.events, update, allowed, self.bot, self.first, end,
                                  revoke_also=self.direct.events if self.direct is not None else None,
                                  coverage_end=start, withdrawals=self.withdrawals)
                    if self.direct is not None:
                        self.direct.ingest(update, self.bot, self.first, end, self.events,
                                           coverage_end=start, withdrawals=self.withdrawals)
                if len(self.events) + (len(self.direct.events) if self.direct is not None else 0) > tg._MAX_EVENTS:
                    raise tg.TelegramUnavailable("bot queue overloaded")
                del update
            complete = len(batch) < 100
            del batch
            if self.member and not self.enrolled and self.direct is None:
                self.first = self.through = 0
                self.events.clear()
                return
            if complete:
                # A fresh clock never extends coverage before the group was
                # verified. A mention queued before enrollment cannot count.
                self.events = {k: row for k, row in self.events.items()
                               if row["mint"] in self.verified
                               and row["posted_at"] >= self.verified[row["mint"]].start}
                self.through = start
                if self.direct is not None:
                    # Keep the entire [start - 600, start) window, even when
                    # the poll crosses a second. Later posts wait for next time.
                    self.direct.prune(start, end)
                return
        raise tg.TelegramUnavailable("bot queue backlog")

    async def read(self, key, uid, candidates, pool):
        async with tg._transport() as transport:
            values = await asyncio.gather(*(tg._api(transport, key, method)
                                            for method in ("getMe", "getWebhookInfo")),
                                          return_exceptions=True)
            for value in values:
                if isinstance(value, tg.TelegramUnavailable):
                    raise value
            bot = _bot(values[0], uid, values[1])
            if self.bot and self.bot != bot:
                self.reset()
            self.bot = bot
            now = int(time.time())
            if not self.first:
                self.first = now
            previous_groups = self._enrollment()
            checked = await self.discover(transport, key, candidates, pool, now)
            if self.member:
                await self.check_memberships(transport, key, uid, now, checked)
                if self.direct is not None:
                    self.direct.update(candidates, pool, self.enrolled, time.time(), self.first)
            if _config()[2] != self.fingerprint:
                raise tg.TelegramUnavailable(_diagnostic("configuration changed"))
            await self.poll(transport, key, previous_groups=previous_groups)
            if _config()[2] != self.fingerprint:
                raise tg.TelegramUnavailable(_diagnostic("configuration changed"))

    async def refresh(self, key, uid, candidates, pool):
        tick, now = time.monotonic(), int(time.time())
        if self.through and (not 0 <= now - self.through <= tg._GAP
                             or not 0 <= tick - self.tick <= tg._GAP
                             or abs((now - self.through) - (tick - self.tick)) > 10):
            self.reset("bot coverage gap")
        if tick < self.retry:
            return self.public()
        self.tick = tick
        try:
            async with asyncio.timeout(6.5):
                await self.read(key, uid, candidates, pool)
            self.error = ""
            asyncio.get_running_loop().call_later(tg._GAP + 1, self.expire, tick)
        except asyncio.CancelledError:
            self.reset("bot poll interrupted")
            raise
        except tg.TelegramUnavailable as exc:
            self.retry = tick + exc.delay
            self.reset(exc.status)
        except Exception:
            self.reset(_diagnostic("poll unavailable"))
        return self.public()


def disconnect():
    session = _SESSIONS.pop(asyncio.get_running_loop(), None)
    if session is not None:
        session.reset(_diagnostic("configuration changed"))


async def prepare(candidates, pool=()) -> dict[str, str]:
    """Check public bindings and acknowledge the dedicated queue once per scan."""
    loop = asyncio.get_running_loop()
    async with _LOCKS.setdefault(loop, asyncio.Lock()):
        tg.forget_window()
        try:
            key, uid, fp = _config()
        except tg.TelegramUnavailable as exc:
            disconnect()
            return {"Telegram stream": _label() + exc.status}
        state = _SESSIONS.get(loop)
        if state is None or state.fingerprint != fp:
            disconnect()
            _SESSIONS[loop] = state = _Stream(fp, member=member_mode(),
                                               direct=DirectWindow() if direct_mode() else None)
        return await state.refresh(key, uid, candidates, pool)


def sample(mint: str, end: int) -> tuple[list[dict], int, str]:
    """Return sanitized, exact-mint observations for this scan only."""
    state = _SESSIONS.get(asyncio.get_running_loop())
    try:
        fp = _config()[2]
    except tg.TelegramUnavailable:
        disconnect()
        return [], end, _label() + _diagnostic("profile invalid")
    if not state or state.fingerprint != fp:
        disconnect()
        return [], end, _label() + _diagnostic("configuration changed")
    if state.error:
        return [], end, _label() + state.error
    if state.withdrawals.overflow:
        return [], end, _label() + "bot queue overloaded"
    if state.member and mint not in state.enrolled and state.direct is None:
        return [], end, state.current.get(mint) or "No verified public discussion"
    if (type(end) is not int or not state.through or end < state.through
            or not 0 <= time.time() - state.through <= _STREAM_LAG
            or not 0 <= time.monotonic() - state.tick <= _STREAM_LAG + 7):
        return [], end, _label() + "bot coverage gap"
    if state.direct is not None and mint not in state.enrolled:
        return state.direct.sample(mint, state.through, state.first, time.time())
    if issue := state.current.get(mint, "No verified public discussion"):
        return [], end, issue
    binding = state.verified.get(mint)
    if (not binding or not 0 <= state.through - binding.checked <= 7):
        return [], end, "Public group unavailable"
    if state.through - max(binding.start, state.first) < tg._WINDOW:
        return [], end, _label() + "warming up (10m)"
    rows = [{k: row[k] for k in ("mint", "posted_at", "id", "sender_id", "forwarded", "phrase_id")}
            for row in state.events.values() if row["mint"] == mint
            and row["group_id"] == binding.ref.chat_id and row["group_handle"] == binding.ref.handle
            and state.through - tg._WINDOW <= row["posted_at"] < state.through]
    return rows, state.through, "" if rows else "No opt-ins for this mint"


def sample_source(mint: str) -> str:
    """Display provenance only. Never infer a positive vote from this label."""
    if not direct_mode():
        return ""
    state = _SESSIONS.get(asyncio.get_running_loop())
    if not state or state.error or state.withdrawals.overflow or state.direct is None:
        return ""
    try:
        if _config()[2] != state.fingerprint:
            return ""
    except tg.TelegramUnavailable:
        return ""
    if mint in state.enrolled and mint in state.current:
        return "Verified group"
    return "Direct opt-ins" if mint in state.direct.selected else ""


def direct_progress(mint: str) -> dict:
    """Display-only counts. No names, comments, identifiers or inferred votes."""
    if sample_source(mint) != "Direct opt-ins":
        return {}
    state = _SESSIONS.get(asyncio.get_running_loop())
    if (not state or not state.direct or state.error or state.withdrawals.overflow
            or mint in state.enrolled or mint not in state.direct.selected
            or not state.first or not state.through
            or not 0 <= time.time() - state.through <= _STREAM_LAG
            or not 0 <= time.monotonic() - state.tick <= _STREAM_LAG + 7):
        return {}
    return state.direct.progress(mint, state.through, state.first, time.time())


async def instructions() -> str:
    """Show only the public bot handle on the owner's private console."""
    from data import social_access
    try:
        access = social_access._read("telegram")
        key = access["TELEGRAM_BOT_TOKEN"]
        uid = tg._identity(key)
        async with asyncio.timeout(5), tg._transport() as transport:
            me = await tg._api(transport, key, "getMe")
        if (not isinstance(me, dict) or type(me.get("id")) is not int or me["id"] != uid
                or me.get("is_bot") is not True or not isinstance(me.get("username"), str)
                or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", me["username"])):
            raise ValueError
    except Exception:
        return "Could not check the saved bot. Use Check Social for its connection status."
    name = "@" + me["username"]
    status = ("On" if access.get("ENABLE_TELEGRAM_GUEST") == "true"
              and me.get("supports_guest_queries") is True else "Off or awaiting verification")
    return f"""
Telegram Guest Mode   {status}
The bot never sends a reply. Do not post in groups where this is unwelcome.

Notice for voluntary contributors
Your submission can influence a real-money automated trade. Pip compares
original authors and activity for this token over ten minutes. It does not
save chat text. It temporarily holds a timestamp, token address, a public group
reference and keyed fingerprints to check repeats and withdrawals. Aggregate
vote history stays.
Telegram and the public group can keep your post. Never include private data.

To opt in for one message, start a new public group message, without a reply
or forward. Replace each placeholder and use your own original comment.
{name} PIPSHARE I consent to live trading analysis <mint> <comment>

Withdraw from the current sample by sending this separate mention.
{name} PIPFORGET
This excludes submissions from the same second. To opt back in, send a
new contribution later.
Withdrawal cannot undo trades, saved aggregate decisions or Telegram posts.
"""
