"""Synthetic attachments only. Run with Python 3.12 -B -I -S."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

validate = run_path(str(Path(__file__).with_name("audit.py")))["validate"]


def _pair():
    screen = dict(at=100, migration_at=60,
                  buy=dict(at=90, expires_at=None),
                  sale=dict(at=99, expires_at=151))
    receipts = dict(buy=dict(requested_at=90, received_at=91),
                    sale=dict(requested_at=99, received_at=100))
    return screen, receipts


def _shift_request(screen, receipts, side, stamp):
    screen[side]["at"] = receipts[side]["requested_at"] = stamp


class CrossStageTest(unittest.TestCase):
    def setUp(self):
        self.market = dict(at_ms=100000, migration_ms=60000, market_ms=60000)
        self.screen, self.receipts = _pair()

    def check(self, review=150):
        return validate(self.market, self.screen, self.receipts, review)

    def test_inclusive_market_and_quote_ages(self):
        original = deepcopy((self.market, self.screen, self.receipts))
        self.assertIsNone(self.check())
        self.assertEqual(original, (self.market, self.screen, self.receipts))

    def test_stale_market_or_migration_independently(self):
        for name in ("market_ms", "migration_ms"):
            for age_at_scan, review in ((90001, 100), (40001, 150)):
                market = dict(self.market, **{name: self.market["at_ms"]-age_at_scan})
                screen = dict(self.screen, migration_at=market["migration_ms"]/1000)
                with self.subTest(name=name, review=review), self.assertRaises(ValueError):
                    validate(market, screen, self.receipts, review)

    def test_proof_timestamp_after_scan_rejected_even_before_review(self):
        for name in ("market_ms", "migration_ms"):
            market = dict(self.market, **{name: 100001})
            screen = dict(self.screen, migration_at=market["migration_ms"]/1000)
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(market, screen, self.receipts, 110)

    def test_exact_cross_stage_join_without_rounding(self):
        self.market.update(at_ms=100001, migration_ms=60001, market_ms=60002)
        self.screen.update(at=100.001, migration_at=60.001)
        self.assertIsNone(self.check())
        for key in ("at", "migration_at"):
            altered = dict(self.screen, **{key: self.screen[key]+0.000001})
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(self.market, altered, self.receipts, 150)

    def test_request_interval_not_receipt_interval(self):
        _shift_request(self.screen, self.receipts, "buy", 87)
        self.assertIsNone(self.check(140))
        _shift_request(self.screen, self.receipts, "buy", 86.999)
        with self.assertRaises(ValueError):
            self.check(140)

    def test_late_receipt_does_not_refresh_stale_request(self):
        _shift_request(self.screen, self.receipts, "buy", 89.999999)
        with self.assertRaises(ValueError):
            self.check()

    def test_request_time_must_match_quote(self):
        for side in ("buy", "sale"):
            screen, receipts = _pair()
            receipts[side]["requested_at"] += 0.001
            with self.subTest(side=side), self.assertRaises(ValueError):
                validate(self.market, screen, receipts, 150)

    def test_request_receipt_order(self):
        for side, received in (("buy", 89.999), ("buy", 99.001), ("sale", 98.999), ("sale", 100.001)):
            screen, receipts = _pair()
            receipts[side]["received_at"] = received
            with self.subTest(side=side, received=received), self.assertRaises(ValueError):
                validate(self.market, screen, receipts, 150)
        self.receipts["buy"]["received_at"] = 99
        self.assertIsNone(self.check())
        with self.assertRaises(ValueError):
            self.check(99.999)

    def test_expiry_strict_for_each_leg(self):
        for side in ("buy", "sale"):
            for expiry in (None, 150.001):
                self.screen[side]["expires_at"] = expiry
                self.assertIsNone(self.check())
            for expiry in (150, 149.999, 0, False):
                self.screen[side]["expires_at"] = expiry
                with self.subTest(side=side, expiry=expiry), self.assertRaises(ValueError):
                    self.check()
            self.screen[side]["expires_at"] = None

    def test_missing_clocks_or_legs_fail_closed(self):
        for section in (self.market, self.screen, self.receipts, self.screen["buy"],
                        self.screen["sale"], self.receipts["buy"], self.receipts["sale"]):
            for key in list(section):
                prior = section.pop(key)
                with self.subTest(key=key), self.assertRaises(ValueError):
                    self.check()
                section[key] = prior

    def test_non_numeric_nonfinite_and_unsafe_values(self):
        for bad in (True, False, None, "150", 0, -1, float("inf"), float("nan")):
            with self.subTest(review=bad), self.assertRaises(ValueError):
                self.check(bad)
        for bad in (100000.0, True, None, 0, -1, 2**53):
            with self.subTest(ms=bad), self.assertRaises(ValueError):
                validate(dict(self.market, at_ms=bad), self.screen, self.receipts, 150)

    def test_stale_even_without_explicit_expiry(self):
        self.screen["sale"]["expires_at"] = None
        self.market.update(market_ms=97000, migration_ms=97000)
        self.screen["migration_at"] = 97
        with self.assertRaises(ValueError):
            self.check(159.001)


if __name__ == "__main__":
    unittest.main()
