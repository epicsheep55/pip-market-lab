"""Crash and concurrency tests on disposable SQLite files, with no provider."""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from data import weir_quota as q

DAY = 20600 * 86400
NOW = DAY + 3600


class Journal(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "quota.sqlite3"
        self.enterContext(patch.object(q, "_PATH", self.path))
        self.enterContext(patch.object(q, "time", return_value=NOW))

    def spent(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT sum(coalesce(billed, held)) FROM quota").fetchone()[0]

    def test_previous_ledger_preserves_all_entries_and_unsettled_receipts(self):
        old = [(DAY, -1, 2, 2, NOW-2500), (NOW-800, 0, 0, 0, NOW+1000),
               (NOW-800, 1, 15, 8, NOW+2000), (NOW-800, 2, 15, None, NOW+2400)]
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(q._PREVIOUS)
            db.executemany("INSERT INTO quota VALUES (?,?,?,?,?)", old)
            db.commit()
        with self.assertRaises(q.Cooling):
            q.start(50, NOW)
        self.assertIn("25 free credits", q.usage_text(50))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM quota ORDER BY at,page").fetchall(),old)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone(), ("ok",))
        self.assertEqual(q.start(50,NOW+2600).remaining,25)

    def test_legacy_ledger_waits_until_third_reservation_and_survives_rollback(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(q._PREVIOUS)
        sample = q.start(50, NOW, early=True)
        for page, cost in [(1, 10), (2, 7)]:
            q.reserve(sample, page, NOW, 1800)
            q.settle(sample, page, cost, NOW, 1800)
        self.assertIn("17 free credits", q.usage_text(50))

        def inspect():
            with closing(sqlite3.connect(self.path)) as db:
                sql = db.execute("SELECT sql FROM sqlite_master WHERE name='quota'").fetchone()[0]
                return q._shape(sql), db.execute("SELECT * FROM quota ORDER BY at,page").fetchall()

        expected = inspect()
        self.assertEqual(expected[0], q._shape(q._PREVIOUS))
        with self.assertRaises(q.QuotaError):
            with q._transaction() as db:
                q._schema(db, allow_third=True)
                raise q.QuotaError()
        self.assertEqual(inspect(), expected)
        q.reserve(sample, 3, NOW, 1800)
        schema, rows = inspect()
        self.assertEqual(schema, q._shape(q._SCHEMA))
        self.assertEqual(rows[:-1], expected[1])
        self.assertEqual(rows[-1], (NOW, 3, 10, None, NOW + 1800))
        self.assertEqual(self.spent(), 27)
        q.settle(sample, 3, 1, NOW, 1800)
        self.assertEqual(self.spent(), 18)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(q._PREVIOUS.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
            self.assertEqual(q._remaining(db, NOW, 50), 32)

    def test_unknown_ledger_is_not_overwritten(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE quota(at INTEGER)")
            db.execute("INSERT INTO quota VALUES(71)")
            db.commit()
        with self.assertRaises(q.QuotaError):
            q.start(50,NOW)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM quota").fetchall(),[(71,)])

    def test_three_early_reservations_bound_and_restart(self):
        sample=q.start(50,NOW,early=True)
        self.assertEqual((sample.size,sample.pages,sample.remaining),(9,3,30))
        for i in (1,2):
            q.reserve(sample,i,NOW,1800)
            with self.assertRaises(q.QuotaError):
                q.reserve(sample,i+1,NOW,1800)
            q.settle(sample,i,10,NOW,1800)
        q.reserve(sample,3,NOW,1800)
        self.assertEqual(self.spent(),30)
        for i in (3,4):
            with self.assertRaises(q.QuotaError):
                q.reserve(sample,i,NOW,1800)
        with self.assertRaises(q.ReservedForDecision):
            q.start(50,NOW+3600,early=True)
        current=q.start(50,NOW+3600)
        self.assertEqual((current.remaining,current.pages),(20,2))

    def test_ordinary_samples_never_send_a_third_page(self):
        sample=q.start(50,NOW)
        for i in (1,2):
            q.reserve(sample,i,NOW,1800)
            q.settle(sample,i,1,NOW,1800)
        with self.assertRaises(q.QuotaError):
            q.reserve(sample,3,NOW,1800)
        self.assertEqual(self.spent(),2)

    def test_status_counts_reservations_and_never_spends(self):
        self.assertIn("off", q.usage_text(0))
        self.assertFalse(self.path.exists())
        q.seed_usage(2, observed_at=NOW - 3600)
        self.assertIn("2 free credits", q.usage_text(50))
        sample = q.start(50, NOW)
        q.reserve(sample, 1, NOW, 1800)
        self.assertIn("23 free credits", q.usage_text(50))
        self.assertIn("01:30 UTC", q.usage_text(50))
        self.assertIn("insufficient room", q.usage_text(25))
        q.settle(sample, 1, 3, NOW, 1800)
        self.assertIn("5 free credits", q.usage_text(50))
        self.assertEqual(self.spent(), 5)
        with patch.object(q, "time", return_value=NOW + 86400):
            self.assertIn("0 free credits", q.usage_text(50))
        self.path.write_bytes(b"damaged quota file")
        self.assertIn("blocked", q.usage_text(50))

    def test_seed_is_a_cumulative_daily_floor_not_a_repeat_charge(self):
        q.seed_usage(2, observed_at=NOW)
        q.seed_usage(2, observed_at=NOW)
        q.seed_usage(1, observed_at=NOW - 180)
        self.assertEqual(self.spent(), 2)
        with self.assertRaises(q.Cooling):
            q.start(50, NOW + 1799)
        sample = q.start(50, NOW + 1800)
        self.assertEqual((sample.size, sample.remaining), (20, 48))
        q.seed_usage(5, observed_at=NOW)
        self.assertEqual(self.spent(), 5)
        for amount in (0, -1, True, 51, 2.0):
            with self.assertRaises(q.QuotaError):
                q.seed_usage(amount, observed_at=NOW)
        with self.assertRaises(q.QuotaError):
            q.seed_usage(1, observed_at=NOW + 1)

    def test_duplicate_held_page_and_made_up_receipts_do_not_refund(self):
        sample = q.start(25, NOW)
        with self.assertRaises(q.QuotaError):
            q.reserve(sample, 2, NOW, 1800)
        q.reserve(sample, 1, NOW, 1800)
        for attempt in (1, 2):
            with self.assertRaises(q.QuotaError):
                q.reserve(sample, attempt, NOW, 1800)
        for amount in (0, 13, False, 1.0):
            with self.assertRaises(q.QuotaError):
                q.settle(sample, 1, amount, NOW, 1800)
        self.assertEqual(self.spent(), 12)
        q.settle(sample, 1, 2, NOW, 1800)
        self.assertEqual(self.spent(), 2)
        with self.assertRaises(q.QuotaError):
            q.settle(sample, 1, 1, NOW, 1800)
        q.reserve(sample, 2, NOW, 1800)
        self.assertEqual(self.spent(), 14)

    def test_crash_cannot_create_spending_room(self):
        # Each operation opens its own connection. No settlement if killed
        # between committing the hold and receiving the HTTP response.
        sample = q.start(50, NOW)
        q.reserve(sample, 1, NOW, 2000)
        with self.assertRaises(q.Cooling):
            q.start(50, NOW + 1999)
        second = q.start(50, NOW + 2000)
        self.assertEqual((second.size, second.remaining), (13, 29))
        q.reserve(second, 1, second.at, 1800)
        q.settle(second, 1, 14, second.at, 1800)
        q.reserve(second, 2, second.at, 1800)
        self.assertEqual(self.spent(), 49)
        with self.assertRaises(q.Exhausted):
            q.start(50, NOW + 5000)
        with self.assertRaises(q.QuotaError):
            q.settle(second, 2, 1, NOW + 5000, 1800)
        self.assertEqual(self.spent(), 49)
        self.assertEqual(q.start(25, DAY + 86430).remaining, 25)

    def test_daily_room_must_cover_fifteen_posts_with_a_short_terminal_page(self):
        for remaining in range(51):
            with self.subTest(remaining=remaining):
                size = q._page_size(remaining)
                if remaining < 18:
                    self.assertEqual(size, 0)
                else:
                    self.assertGreaterEqual(2 * size - 1, 15)
                    self.assertLessEqual(2 * (size + 1), remaining)
                    self.assertLessEqual(size, 20)
        q.seed_usage(8, observed_at=NOW - 3600)
        self.assertIn("insufficient room for a 15-post sample", q.usage_text(25))
        with self.assertRaises(q.Exhausted):
            q.start(25, NOW)
        self.assertEqual(self.spent(), 8)
        # Rejection inserted no cooldown. An authorized higher cap can proceed.
        self.assertEqual(q.start(50, NOW).remaining, 42)

    def test_unsettled_first_page_leaves_no_room_under_smaller_cap(self):
        sample = q.start(25, NOW)
        q.reserve(sample, 1, NOW, 1800)
        self.assertEqual(self.spent(), 12)
        with self.assertRaises(q.Exhausted):
            q.start(25, NOW + 1800)
        self.assertEqual(self.spent(), 12)
        self.assertEqual(q.start(25, NOW + 86400).remaining, 25)

    def test_atomic_multi_connection_race(self):
        def start(_):
            try:
                return q.start(50, NOW)
            except q.QuotaError:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            winners = [s for s in pool.map(start, range(8)) if s is not None]
        self.assertEqual(len(winners), 1)
        sample = winners[0]

        def reserve(_):
            try:
                q.reserve(sample, 1, NOW + 1, 1800)
                return 1
            except q.QuotaError:
                return 0

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(reserve, range(8))), 1)
        self.assertEqual(self.spent(), 21)

    def test_midnight_and_clock_rollback(self):
        for stamp in (DAY, DAY + 29, DAY + 86400 - 30):
            with self.assertRaises(q.Cooling):
                q.start(25, stamp)
        sample = q.start(25, DAY + 86400 - 60)
        q.reserve(sample, 1, sample.at, 1800)
        q.settle(sample, 1, 10, sample.at, 1800)
        with self.assertRaises(q.QuotaError):
            q.start(25, NOW)
        with self.assertRaises(q.Cooling):
            q.start(25, DAY + 86400 + 60)
        self.assertEqual(q.start(25, sample.at + 1800).remaining, 25)

    def test_hard_daily_cap_and_reduced_limit(self):
        for bad in (0, 1, 2, 3, -1, False, 50.0, 51):
            with self.assertRaises(q.QuotaError):
                q.start(bad, NOW)
        q.seed_usage(25, observed_at=NOW - 3600)
        with self.assertRaises(q.Exhausted):
            q.start(25, NOW)
        sample = q.start(50, NOW)
        self.assertEqual(sample.size, 11)
        for page in (1, 2):
            q.reserve(sample, page, NOW, 1800)
            q.settle(sample, page, 12, NOW, 1800)
        self.assertEqual(self.spent(), 49)
        with self.assertRaises(q.Exhausted):
            q.start(50, NOW + 1800)

    def test_unavailable_or_corrupted_journal_blocks_instead_of_resetting(self):
        self.path.write_bytes(b"damaged journal")
        with self.assertRaises(q.QuotaError):
            q.start(50, NOW)
        self.assertEqual(self.path.read_bytes(), b"damaged journal")
        with patch.object(q, "_PATH", self.path / "invalid"):
            with self.assertRaises(q.QuotaError):
                q.start(50, NOW)
