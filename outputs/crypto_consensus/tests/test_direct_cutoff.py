"""Deterministic Bot API receipt clocks. No service or profile access."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from data import social, tg_guest, tg_stream
from data.tg_direct_window import DirectWindow
from tests.test_direct_window import DIRECT, MINT, NOW, candidate, direct
from tests.test_tg_guest import NAME


def ready():
    state = tg_guest._Stream("fixture", member=True, bot=NAME.lower(), direct=DirectWindow(),
                             first=NOW - 700, through=NOW - 30)
    for t in range(NOW - 660, NOW + 1, 60):
        state.direct.update([candidate(t)], [], set(), t, state.first)
    return state


async def poll(state, start, end, updates):
    clock = iter((start, end))

    async def replay(_transport, _key, method, **params):
        assert method == "getUpdates"
        return updates

    with patch.object(tg_stream, "_api", replay), \
            patch.object(tg_guest, "time", SimpleNamespace(time=lambda: next(clock))):
        await state.poll(None, "unused")
    return state.direct.sample(MINT, state.through, state.first, end)


class DirectCutoff(unittest.IsolatedAsyncioTestCase):
    async def growth(self, delay, *, late):
        state = ready()
        # Removing the first of nine prior contributors would incorrectly
        # turn +11.11% into +25% and make the growth threshold pass.
        stamps = ([NOW - 600] + [NOW - 556 + 30 * j for j in range(8)]
                  + [NOW - 290 + 29 * j for j in range(10)])
        pending = []
        for i, t in enumerate(stamps, 1):
            if i == 1 and late:
                pending.append(direct(i, t))
            else:
                state.direct.ingest(direct(i, t), state.bot, state.first, NOW, {})
        rows, through, error = await poll(state, NOW, NOW + delay, pending)
        self.assertEqual((through, error), (NOW, ""))
        self.assertEqual(len(rows), 19)
        with patch.dict(os.environ, DIRECT, clear=True), \
                patch.object(social, "time", SimpleNamespace(time=lambda: NOW + delay)):
            sample = social._Sample(through, tuple(social._posts("Telegram", rows, MINT, through, "bot")))
            _, checked, _ = social._compare(social._Sample(through, error="off"), sample)
            fields = social._source_fields("tg", checked)
        self.assertEqual(fields["tg_independent"], 10)
        self.assertEqual(fields["tg_bot_pct"], 0)
        return fields["tg_velocity_pct"]

    async def test_response_latency_preserves_earliest_prior_contributor(self):
        for delay in (0, 1, 7):
            with self.subTest(delay=delay):
                self.assertEqual(await self.growth(delay, late=False), 11.11)

    async def test_late_receipt_preserves_earliest_prior_contributor(self):
        for delay in (0, 1, 7):
            with self.subTest(delay=delay):
                self.assertEqual(await self.growth(delay, late=True), 11.11)

    async def test_cutoff_and_receipt_posts_wait_for_next_poll(self):
        state = ready()
        times = (-601, -600, -1, 0, 1, 7, 8)
        rows, through, error = await poll(state, NOW, NOW+7,
                                         [direct(i, NOW + t) for i, t in enumerate(times, 1)])
        self.assertEqual((through, error), (NOW, ""))
        self.assertEqual([r["posted_at"] - NOW for r in rows], [-600, -1])
        self.assertEqual(state.direct.summary(through), "1 tracked · 2 accepted in 10 min")
        self.assertEqual(len(state.direct.events), 5)
        rows, through, error = await poll(state, NOW+30, NOW+31, [])
        self.assertEqual((through, error), (NOW + 30, ""))
        self.assertEqual([r["posted_at"] - NOW for r in rows], [-1, 0, 1, 7])
        self.assertEqual(state.direct.summary(through), "1 tracked · 4 accepted in 10 min")

    def test_invalid_cutoff_cannot_extend_coverage_or_keep_revoked_work(self):
        for invalid in (True, float(NOW), str(NOW), NOW+1, NOW-8):
            with self.subTest(cutoff=invalid):
                state = ready()
                state.direct.ingest(direct(1, NOW-10), state.bot, state.first, NOW,
                                    {}, coverage_end=invalid)
                self.assertFalse(state.direct.events)
                state.direct.ingest(direct(1, NOW-10), state.bot, state.first, NOW, {})
                self.assertTrue(state.direct.events)
                state.direct.ingest(direct(2, NOW, user=4001, forget=True), state.bot,
                                    state.first, NOW, {}, coverage_end=invalid)
                self.assertFalse(state.direct.events)
