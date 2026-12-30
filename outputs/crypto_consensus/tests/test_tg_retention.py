"""Continuity tests for verified Telegram memberships with a rotating shortlist."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from solders.pubkey import Pubkey

from data import social, tg_guest as guest
from data.tg_groups import GroupRef
from tests import test_tg_member as fixture
from tests.test_tg_guest import NOW, MINT, _TOKEN, candidate


class MemberRetention(IsolatedAsyncioTestCase):
    """Synthetic Bot API responses only. No external messages or accounts."""

    step = fixture.Member.step
    rows = fixture.Member.rows
    session = fixture.Member.session
    reply = fixture.Member.reply
    setUp = fixture.Member.setUp
    tearDown = fixture.Member.tearDown

    async def test_enrolled_rotation_keeps_two_verified_windows_but_cannot_vote_in_background(self):
        self.queue = [fixture.contribution(i, NOW - 600 + 50*i) for i in range(1, 6)]
        self.queue += [fixture.contribution(i, NOW - 295 + 27*(i-6)) for i in range(6, 16)]
        await self.step()
        for elapsed in range(60, 600, 60):
            self.now = NOW - 600 + elapsed
            self.calls.clear()
            await guest.prepare([], [])
            self.assertEqual([m for m, _ in self.calls].count("getChat"), 2)
            self.assertEqual([m for m, _ in self.calls].count("getChatMember"), 1)
            self.assertEqual([m for m, _ in self.calls].count("getUpdates"), 1)
            self.assertFalse(self.rows()[0])
            self.assertFalse(await social.guest_can_contribute(MINT, self.now))
        self.now = NOW
        await self.step()
        self.assertEqual(len(self.rows()[0]), 15)
        self.assertTrue(await social.guest_can_contribute(MINT, NOW))
        self.queue.append(fixture.contribution(16, NOW, forget=True, user=4015))
        await self.step()
        self.assertFalse(await social.guest_can_contribute(MINT, NOW))

    async def test_membership_does_not_refresh_missing_market_listing(self):
        await self.step()
        start = self.now
        for elapsed in range(60, guest._LINK_AGE + 1, 60):
            self.now = start + elapsed
            await guest.prepare([], [])
            self.assertEqual(self.session.verified[MINT].seen, start)
            self.assertEqual(self.session.verified[MINT].checked, self.now)
            self.assertEqual(self.session.verified[MINT].start, start)
        self.now += 1
        self.calls.clear()
        await guest.prepare([], [])
        self.assertNotIn(MINT, self.session.verified)
        self.assertFalse(self.session.enrolled)
        self.assertNotIn("getUpdates", [m for m, _ in self.calls])
        await self.step()
        self.assertEqual(self.rows()[2], "Member mode · warming up (10m)")

    async def test_same_second_repoll_checks_reciprocal_binding_again(self):
        await self.step()
        self.chat["linked_chat_id"] = None
        self.calls.clear()
        await guest.prepare([], [])
        self.assertNotIn("getUpdates", [m for m, _ in self.calls])
        self.assertFalse(self.session.enrolled)

    async def test_removed_member_drops_opt_ins_before_background_poll(self):
        await self.step()
        self.now += 60
        self.queue.append(fixture.contribution(1, self.now - 1))
        await guest.prepare([], [])
        self.assertTrue(self.session.events)
        self.now += 60
        self.calls.clear()
        self.role["status"] = "left"
        await guest.prepare([], [])
        self.assertFalse(self.session.events)
        self.assertFalse(self.session.enrolled)
        self.assertNotIn("getUpdates", [m for m, _ in self.calls])

    def full(self, *, all_enrolled=False):
        state = guest._Stream("fixture", member=True, first=self.now - 600)
        for i in range(guest._MAX_GROUPS):
            mint = str(Pubkey.from_bytes(bytes([i + 1]) * 32))
            handle = "listedgroup" + str(i)
            ref = GroupRef(-500 - i, handle, -500 - i, handle)
            state.verified[mint] = guest._Binding(ref, self.now - 600, self.now - 100 + i, self.now)
            if not i or all_enrolled:
                state.enrolled.add(mint)
        return state

    async def test_full_rotation_prefers_non_members_to_a_quiet_enrolled_group(self):
        state = self.full()
        enrolled = state.enrolled.copy()
        ref = GroupRef(-900, "newgroup", -900, "newgroup")
        with patch.object(guest, "resolve", return_value=ref):
            await state.discover(None, _TOKEN, [candidate(self.now, link="https://t.me/newgroup")],
                                 [], self.now)
        self.assertEqual(len(state.verified), guest._MAX_GROUPS)
        self.assertIn(MINT, state.verified)
        self.assertEqual(state.enrolled, enrolled)

    async def test_full_enrollment_preserves_members_over_optional_background_discovery(self):
        state = self.full(all_enrolled=True)
        enrolled = state.enrolled.copy()
        ref = GroupRef(-900, "newgroup", -900, "newgroup")
        with patch.object(guest, "resolve", return_value=ref):
            await state.discover(None, _TOKEN, [], [candidate(self.now, link="https://t.me/newgroup")],
                                 self.now)
        self.assertEqual(set(state.verified), enrolled)
        self.assertEqual(state.enrolled, enrolled)
