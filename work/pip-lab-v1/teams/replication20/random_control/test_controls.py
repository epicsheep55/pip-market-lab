"""Small synthetic controls run offline with Python 3.12 under -I -S -B."""
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace


C = SimpleNamespace(**runpy.run_path(str(Path(__file__).resolve().with_name('controls.py'))))


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.first = C.Bar(100, 106, 93, 104)
        self.slot = C.Slot(0, 1, 'open', 1)

    def test_budget(self):
        for bp, fixed in C.FEES.values():
            cents = 10 * (620_000 + 2 * fixed)
            self.assertTrue(C.affordable(cents, fixed))
            self.assertFalse(C.affordable(cents - 1, fixed))
        self.assertFalse(C.affordable(999_000_000, 101_000))

    def test_fees(self):
        self.assertEqual(C.net_profit(100, 85, 20, 3100), -101_306)
        self.assertEqual(C.net_profit(100, 85, 50, 6200), -110_657)
        self.assertEqual(C.net_profit(100, 100, 20, 3100), -8_678)
        self.assertEqual(C.net_profit(100, 100, 50, 6200), -18_585)

    def test_gap_priority(self):
        self.assertEqual(C.settle(self.slot, [self.first, C.Bar(80, 102, 71, 98)]), (1, 'gap', 8000))

    def test_open_touch_priority(self):
        self.assertEqual(C.settle(self.slot, [self.first, C.Bar(85, 102, 71, 98)]), (1, 'stop_open', 8500))

    def test_cross_before_low(self):
        self.assertEqual(C.settle(self.slot, [self.first, C.Bar(95, 102, 71, 98)]), (1, 'scheduled_open', 9500))

    def test_stop_on_entry_day(self):
        self.assertEqual(C.settle(self.slot, [C.Bar(101, 105, 85, 104), self.first]), (0, 'stop_day', 8585))

    def test_close_after_intraday_checks(self):
        for phase in ['close', 'day']:
            slot = C.Slot(0, 1, phase, 1)
            self.assertEqual(C.settle(slot, [self.first, self.first]), (1, 'scheduled_close', 10400))
            self.assertEqual(C.settle(slot, [self.first, C.Bar(90, 103, 85, 98)]), (1, 'stop_day', 8500))

    def test_exposure_and_overlap(self):
        self.assertEqual(self.slot.length, 2)
        with self.assertRaises(ValueError):
            C.validate_slots([self.slot, C.Slot(1, 3, 'open', 2)], 4)
        C.validate_slots([self.slot, C.Slot(2, 3, 'open', 2)], 4)

    def test_calendar(self):
        self.assertEqual(C.as_date(0), '2024-01-01')
        self.assertEqual(C.as_date(1064), '2026-11-30')
        self.assertEqual(C.as_index('2024-03-01'), 60)
        with self.assertRaises(ValueError):
            C.as_index('2023-12-31')
        with self.assertRaises(ValueError):
            C.as_index('2026-12-01')

    def test_seam(self):
        slots = [self.slot, C.Slot(3, 5, 'close', 2)]
        self.assertEqual(C.shift(slots, 0, 7), slots)
        self.assertIsNone(C.shift(slots, 2, 7))
        self.assertIsNone(C.shift(slots, 3, 7))
        self.assertIsNone(C.shift(slots, 6, 7))
        self.assertEqual(C.shift(slots, 4, 7),
                         [C.Slot(0, 2, 'close', 2), C.Slot(4, 5, 'open', 1)])

    def test_disabled_stops(self):
        prices = [C.Bar(100, 105, 70, 94), C.Bar(72, 97, 60, 82)]
        self.assertEqual(C.settle(self.slot, prices, False), (1, 'scheduled_open', 7200))
        close = C.Slot(0, 1, 'close', 1)
        self.assertEqual(C.settle(close, prices, False), (1, 'scheduled_close', 8200))

    def test_truncate_without_rescheduling(self):
        slots = [self.slot, C.Slot(2, 3, 'close', 2)]
        prices = [C.Bar(100, 102, 80, 87)] + [self.first] * 3
        p, attempts = C.score(prices, slots, 'standard', 'stopped', 1, {0, 1, 2, 3})
        self.assertEqual((p['realized_days'], p['planned_days'], p['overlap_days']), (3, 4, 3))
        self.assertEqual(p['truncations'], 1)
        self.assertEqual(attempts[1]['start'], '2024-01-03')
        self.assertEqual(attempts[1]['cash_before'], C.OPENING - 101_306)
        p, _ = C.score(prices, slots, 'standard', 'duration', 1, {0, 1, 2, 3})
        self.assertEqual((p['truncations'], p['realized_days']), (0, 4))

    def test_budget_denial_stays_visible(self):
        p, attempts = C.score([self.first]*2, [self.slot], 'stress', 'stopped', 1, {0, 1}, 6_300_000)
        self.assertEqual((p['realized_days'], p['closed'], p['denied'], p['net']), (0, 0, 1, 0))
        self.assertEqual(attempts[0]['reason'], 'denied')


if __name__ == '__main__':
    unittest.main()
