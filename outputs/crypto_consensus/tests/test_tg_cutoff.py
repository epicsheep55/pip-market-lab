"""Synthetic queue timing and revocation. No client, accounts, or external calls."""
import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from weakref import WeakKeyDictionary

from data import social, tg_guest as guest, tg_stream as tg
from data.tg_direct_window import DirectWindow
from data.tg_groups import GroupRef
from tests.test_direct_window import DIRECT, direct
from tests.test_tg_guest import CHAT, CONFIG as GUEST, LABEL, MINT, NAME, NOW, mention
from tests.test_tg_member import CONFIG as MEMBER, contribution


class FixedWindow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(guest, "_SESSIONS", WeakKeyDictionary()))
        self.enterContext(patch.object(tg, "_RESET_CUTOFFS", WeakKeyDictionary()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def ready(self, profile):
        os.environ.clear()
        os.environ.update(profile)
        state = guest._Stream(guest._config()[2], member=guest.member_mode(), bot=NAME.lower(),
                              first=NOW - 700, through=NOW - 30, tick=100,
                              direct=DirectWindow() if guest.direct_mode() else None)
        state.verified[MINT] = guest._Binding(GroupRef(CHAT, LABEL, CHAT, LABEL), NOW-700, NOW, NOW)
        if state.member:
            state.enrolled.add(MINT)
        state.current[MINT] = ""
        guest._SESSIONS[asyncio.get_running_loop()] = state
        return state

    async def poll(self, state, updates, *, start=NOW, delay=0, first_delay=None):
        async def replay(transport, key, method, **params):
            self.assertEqual(method, "getUpdates")
            return [u for u in updates if u["update_id"] >= params["offset"]][:100]

        state.verified[MINT].checked = start
        ticks = iter([start] if first_delay is None else [start, start + first_delay])
        clock = SimpleNamespace(time=lambda: next(ticks, start + delay), monotonic=lambda: 100)
        with patch.object(guest, "time", clock), patch.object(tg, "_api", replay):
            await state.poll(None, "unused")
            return guest.sample(MINT, start + delay)

    async def test_exact_boundaries_across_pages_and_following_scan(self):
        for profile, make in ((GUEST, mention), (MEMBER, contribution), (DIRECT, contribution)):
            with self.subTest(mode=tuple(sorted(profile))):
                state = self.ready(profile)
                # Only page two is late enough to admit a post dated +2.
                updates = [{"update_id": i} for i in range(1, 100)]
                updates.append(make(100, NOW + 2))
                updates += [make(i, NOW + lag) for i, lag in
                            enumerate((-601, -600, -1, 0, 1, 2, 7, 8), 101)]
                rows, through, error = await self.poll(state, updates, first_delay=1, delay=7)
                self.assertEqual((through, error), (NOW, ""))
                self.assertEqual([r["posted_at"] - NOW for r in rows], [-600, -1])
                self.assertEqual(len(state.events), 6)
                rows, _, error = await self.poll(state, [], start=NOW + 30)
                self.assertFalse(error)
                self.assertEqual([r["posted_at"] - NOW for r in rows], [-1, 0, 1, 2, 7])

    async def test_late_baseline_cannot_turn_eleven_percent_into_twenty_five(self):
        for profile, make in ((GUEST, mention), (MEMBER, contribution)):
            for delay in (0, 1, 7):
                with self.subTest(mode=tuple(sorted(profile)), delay=delay):
                    state = self.ready(profile)
                    stamps = [-600] + [-550 + i * 30 for i in range(8)] + [-290 + i * 30 for i in range(10)]
                    rows, end, error = await self.poll(state, [make(i, NOW + lag)
                                                       for i, lag in enumerate(stamps, 1)], delay=delay)
                    self.assertEqual((len(rows), end, error), (19, NOW, ""))
                    sample = social._Sample(end, tuple(social._posts("Telegram", rows, MINT, end, "bot")))
                    with patch.object(social, "time", SimpleNamespace(time=lambda: NOW + delay)):
                        info = social._source_fields("tg", sample)
                    self.assertEqual((info["tg_independent"], info["tg_velocity_pct"]), (10, 11.11))

    async def test_delayed_replay_older_withdrawal_and_explicit_new_consent(self):
        for profile, make, revoke in ((GUEST, mention, mention), (MEMBER, contribution, contribution),
                                      (DIRECT, contribution, direct)):
            with self.subTest(mode=tuple(sorted(profile))):
                state = self.ready(profile)
                updates = [make(1, NOW-25), revoke(2, NOW-20, user=4001, forget=True),
                           make(3, NOW-21, user=4001), make(4, NOW-20, user=4001),
                           make(5, NOW-22), revoke(6, NOW-1000, user=4001, forget=True),
                           make(7, NOW-21, user=4001)]
                rows, _, _ = await self.poll(state, updates)
                self.assertEqual([r["posted_at"] for r in rows], [NOW-22])
                rows, _, _ = await self.poll(state, [make(8, NOW-19, user=4001)])
                self.assertEqual([r["posted_at"] for r in rows], [NOW-22, NOW-19])
                # A stale withdrawal must prevent replay of the contribution it erased.
                rows, _, _ = await self.poll(state, [revoke(9, NOW-1000, user=4001, forget=True),
                                                     make(10, NOW-19, user=4001),
                                                     make(11, NOW-18, user=4001)])
                self.assertEqual([r["posted_at"] for r in rows], [NOW-22, NOW-18])
                self.assertEqual(state.withdrawals.cutoffs, {tg._tag("author", "4001"): NOW-19})

    async def test_bounded_overflow_never_evicts_live_withdrawals_or_publishes_partial_activity(self):
        state = self.ready(DIRECT)
        with patch.object(tg, "_MAX_EVENTS", 1):
            await self.poll(state, [direct(1, NOW - 601, forget=True), direct(2, NOW, forget=True)])
            self.assertEqual(state.withdrawals.cutoffs, {tg._tag("author", "4002"): NOW})
            self.assertFalse(state.withdrawals.overflow)
            rows, _, issue = await self.poll(state, [direct(3, NOW, forget=True),
                                                     contribution(4, NOW-1, user=4002),
                                                     contribution(5, NOW-1, user=4003)])
            self.assertFalse(rows or state.events)
            self.assertIn("overloaded", issue)
            self.assertIn("overloaded", state.public()["Telegram stream"])
            self.assertFalse(guest.sample_source(MINT))
            self.assertEqual(len(state.withdrawals.cutoffs), 1)
            self.assertNotIn(str(NOW), repr(state.withdrawals))
            for delta in range(100, 701, 100):
                # A subsequent overflow extends the pause once. A redelivery
                # of the same timestamp cannot extend it to the receipt time.
                updates = ([direct(6, NOW + 100, forget=True)] if delta == 100 else
                           [direct(7, NOW + 100, user=4006, forget=True)] if delta == 200 else [])
                rows, _, issue = await self.poll(state, updates, start=NOW + delta)
                self.assertFalse(rows)
                self.assertIn("overloaded", issue)
            rows, _, issue = await self.poll(state, [contribution(8, NOW + 700)], start=NOW + 701)
            self.assertEqual((len(rows), issue), (1, ""))
            self.assertFalse(state.withdrawals.cutoffs or state.withdrawals.overflow)

    async def test_reset_drops_author_keys_but_blocks_same_second_replay(self):
        state = self.ready(DIRECT)
        await self.poll(state, [direct(1, NOW, forget=True)])
        guest.disconnect()
        self.assertFalse(state.withdrawals.cutoffs or state.withdrawals.overflow)
        replacement = self.ready(MEMBER)
        rows, _, _ = await self.poll(replacement, [contribution(2, NOW, user=4001),
                                                  contribution(3, NOW+1, user=4001)], start=NOW+2)
        self.assertEqual([r["posted_at"] for r in rows], [NOW+1])
        loop = asyncio.get_running_loop()
        self.assertEqual(tg._RESET_CUTOFFS[loop][0], NOW)
        tg._RESET_CUTOFFS[loop] = NOW, loop.time() - 1
        tg._expire_reset_cutoff()
        self.assertNotIn(loop, tg._RESET_CUTOFFS)
        guest.disconnect()
        self.assertNotIn(loop, tg._RESET_CUTOFFS)

    async def test_rejoined_chat_accepts_current_identity_and_guards_old_handle_until_expiry(self):
        state = self.ready(DIRECT)
        key = guest._group_key(CHAT)
        state.lost_groups[key] = NOW - 600
        service = contribution(1, NOW-1)
        service["message"].pop("text")
        service["message"]["new_chat_members"] = []
        old = contribution(3, NOW-1, chat={"id": CHAT, "type": "supergroup", "username": "old_group"})
        rows, _, _ = await self.poll(state, [service, contribution(2, NOW-1)])
        self.assertEqual(len(rows), 1)
        self.assertTrue(guest._lost_message(old, state.lost_groups, {MINT: state.verified[MINT].ref}))
        rows, _, issue = await self.poll(state, [old], start=NOW+1)
        self.assertEqual((len(rows), issue), (1, ""))
        self.assertEqual(state.offset, 4)
        self.assertFalse(state.lost_groups)
