"""An X duplicate cannot leave a Telegram opt-in sample looking cleaner."""
import os
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from agents.market import tg_scanner
from data import social, tg_stream
from tests.test_direct_window import DIRECT
from tests.test_tg_guest import CONFIG as GUEST, NOW, candidate
from tests.test_tg_member import CONFIG as MEMBER

LEGACY = ({"ENABLE_TELEGRAM_BOT": "true", "TELEGRAM_CONSENT_CONFIRMED": "true"},
          {"ENABLE_TELEGRAM_EXPORT": "true", "TELEGRAM_CONSENT_CONFIRMED": "true"})


def post(i, *, age=30, author=None, wording=None):
    return social._Post("Telegram", str(i), str(author or i), NOW - age,
                        tg_stream.phrase_id(wording or f"unique words {i}"))


def mentions(start, count, *, age=30):
    return [post(i, age=age) for i in range(start, start + count)]


class CrossCopy(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(social, "time", SimpleNamespace(time=lambda: NOW)))
        self.old = mentions(1, 8, age=410)
        self.new = mentions(20, 10)

    async def score(self, current, xposts, *, settings=DIRECT):
        with patch.dict(os.environ, settings, clear=True):
            x = social._Sample(NOW, tuple(replace(p, source="X") for p in xposts))
            if not xposts:
                x = social._Sample(NOW, error="off")
            tg = social._Sample(NOW, tuple(self.old + current))
            _, checked, copies = social._compare(x, tg)
            info = social._source_fields("tg", checked)
            token = replace(candidate(NOW), **info, **copies)
            result = await tg_scanner(SimpleNamespace(token=token, now=NOW))
            return result["vote"], info, copies

    async def test_observed_x_coordination_blocks_ten_other_authors(self):
        echo = mentions(50, 6)
        for profile in (DIRECT, MEMBER, GUEST, *LEGACY):
            with self.subTest(mode=tuple(sorted(profile))):
                vote, info, counts = await self.score(self.new + echo, echo, settings=profile)
                self.assertEqual(counts["tg_x_copies"], 6)
                self.assertEqual((info["tg_independent"], info["tg_velocity_pct"]), (10, 25))
                self.assertEqual((info["tg_bot_pct"], vote), (37.5, "NO"))

    async def test_exact_threshold_once_per_message_including_overlap(self):
        # Each copy also repeats wording and the same account, but is a
        # single suspicious message. Four among sixteen are exactly 25%.
        clean = mentions(20, 12)
        echo = [post(i, author=73, wording="repeated claim") for i in range(40, 44)]
        vote, info, counts = await self.score(clean + echo, echo)
        self.assertEqual(counts["tg_x_copies"], 4)
        self.assertEqual(info["tg_independent"], 12)
        self.assertEqual((info["tg_bot_pct"], vote), (25, "YES"))

    async def test_repeated_author_in_original_and_copy_and_other_duplicates(self):
        echo = [post(61, author=20)]
        repeat = [post(62, wording="same report"), post(63, wording="same report")]
        vote, info, counts = await self.score(self.new + echo + repeat, echo)
        # One copied phrase, its author's other post, and two duplicate
        # messages without any X matches. All four distinct posts count.
        self.assertEqual(counts["tg_x_copies"], 1)
        self.assertEqual((info["tg_bot_pct"], vote), (30.77, "NO"))

    async def test_copies_cannot_establish_freshness_or_activity(self):
        echo = mentions(50, 5)
        vote, info, _ = await self.score(mentions(20, 10, age=180) + echo, echo)
        self.assertIsNone(info["tg_at"])
        self.assertEqual(vote, "NO")
        vote, info, _ = await self.score(self.new[:9] + echo[:1], echo)
        self.assertEqual((info["tg_independent"], vote), (9, "NO"))

    async def test_old_copies_do_not_inflate_current_risk_or_acceleration(self):
        self.old += [post(100, age=450)]
        vote, info, counts = await self.score(self.new, [self.old[-1]])
        self.assertEqual(counts["tg_x_copies"], 0)
        self.assertEqual((info["tg_bot_pct"], info["tg_velocity_pct"], vote), (0, 11.11, "NO"))

    async def test_bare_mint_or_metadata_is_not_a_previous_worded_author(self):
        self.old += [replace(post(9, age=430), words=tg_stream.phrase_id("")),
                     replace(post(10, age=430), words=None)]
        for profile in LEGACY:
            with self.subTest(mode=tuple(sorted(profile))):
                vote, info, _ = await self.score(self.new, [], settings=profile)
                self.assertEqual((info["tg_velocity_pct"], vote), (25, "YES"))

    async def test_unavailable_x_comparison_does_not_erase_original_telegram_activity(self):
        for profile in (DIRECT, MEMBER, GUEST, *LEGACY):
            with self.subTest(mode=tuple(sorted(profile))):
                vote, info, counts = await self.score(self.new, [], settings=profile)
                self.assertEqual((info["tg_bot_pct"], vote), (0, "YES"))
                self.assertIsNone(counts["tg_x_copies"])

    async def test_legacy_reposts_cannot_supply_growth_freshness_or_reduce_the_baseline(self):
        self.old.append(post(9, age=440))
        echo = [post(i, wording="same post") for i in (41, 42)]
        for profile in LEGACY:
            with self.subTest(mode=tuple(sorted(profile))):
                vote, info, _ = await self.score(self.new + echo, [], settings=profile)
                self.assertEqual((info["tg_mentions"], info["tg_independent"]), (10, 10))
                self.assertEqual((info["tg_velocity_pct"], info["tg_bot_pct"], vote), (11.11, 16.67, "NO"))
                vote, info, _ = await self.score(mentions(20, 10, age=180) + echo, [], settings=profile)
                self.assertIsNone(info["tg_at"])
                self.assertEqual(vote, "NO")
                vote, info, _ = await self.score(self.new, [self.old[-1]], settings=profile)
                self.assertEqual((info["tg_velocity_pct"], vote), (11.11, "NO"))
