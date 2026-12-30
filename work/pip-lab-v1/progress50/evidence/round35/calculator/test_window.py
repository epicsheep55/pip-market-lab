"""Logical millisecond comparisons only. Run with Python 3.12 -B -I -S."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


check = run_path(str(Path(__file__).with_name("window.py")))["check"]
SCAN = 1_800_000_000_000
MARKET = dict(at_ms=SCAN, market_ms=SCAN, migration_ms=SCAN)


def clocks(buy=SCAN, buy_received=SCAN, sale=SCAN, sale_received=SCAN):
    return dict(buy_ms=buy, buy_received_ms=buy_received, sale_ms=sale, sale_received_ms=sale_received)


class WindowTests(TestCase):
    def test_equal_timestamps_and_distinct_scan_sources(self):
        self.assertIs(check(MARKET, clocks(), SCAN), True)
        pair = clocks(SCAN - 10_000, SCAN - 1_500, SCAN - 1_000, SCAN - 500)
        for market in (MARKET, MARKET | {"migration_ms": SCAN-5_000, "market_ms": SCAN-20_000}):
            self.assertIs(check(market, pair, SCAN), True)

    def test_market_age_at_scan_and_review(self):
        for field in ("market_ms", "migration_ms"):
            with self.subTest(field=field):
                boundary = MARKET | {field: SCAN - 90_000}
                self.assertIs(check(boundary, clocks(), SCAN), True)
                self.assertIs(check(boundary, clocks(), SCAN+1), False)
                self.assertIs(check(MARKET | {field: SCAN - 90_001}, clocks(), SCAN), False)
                self.assertIs(check(MARKET | {field: SCAN + 1}, clocks(), SCAN+1), False)
                self.assertIs(check(MARKET | {field: SCAN - 60_000}, clocks(), SCAN+30_000), True)
                self.assertIs(check(MARKET | {field: SCAN - 60_000}, clocks(), SCAN+30_001), False)

    def test_quote_age_measured_from_request(self):
        buy = SCAN - 60_000
        pair = clocks(buy, buy + 1_000, buy + 10_000, SCAN)
        self.assertIs(check(MARKET, pair, SCAN), True)
        self.assertIs(check(MARKET, pair | {"buy_ms": buy - 1}, SCAN), False)
        self.assertIs(check(MARKET, pair, SCAN + 1), False)
        self.assertIs(check(MARKET, clocks(), SCAN + 60_000), True)
        self.assertIs(check(MARKET, clocks(), SCAN + 60_001), False)

    def test_request_spacing_never_uses_receipt_instead(self):
        buy = SCAN-20_000
        exact = clocks(buy, buy+12_000, buy+12_000, SCAN)
        self.assertIs(check(MARKET, exact, SCAN), True)
        self.assertIs(check(MARKET, exact | {"sale_ms": buy+12_001}, SCAN), False)

    def test_every_clock_inversion(self):
        for pair in (clocks(SCAN, SCAN-1), clocks(SCAN-1, SCAN, SCAN-1),
                     clocks(SCAN, SCAN, SCAN, SCAN-1), clocks(sale_received=SCAN+1)):
            with self.subTest(pair=pair):
                self.assertIs(check(MARKET, pair, SCAN+1), False)
        self.assertIs(check(MARKET, clocks(), SCAN-1), False)

    def test_missing_and_inexact_values(self):
        base = dict.fromkeys(MARKET, 1)
        pair = dict.fromkeys(clocks(), 1)
        for bad in (None, False, True, 1.0, Decimal("1"), "1", 1 << 53, -1, [], {}):
            with self.subTest(bad=bad):
                self.assertIs(check(base, pair, bad), False)
                for field in base:
                    self.assertIs(check(base | {field: bad}, pair, 1), False)
                for field in pair:
                    self.assertIs(check(base, pair | {field: bad}, 1), False)
        for field in base:
            self.assertIs(check({k:v for k,v in base.items() if k != field}, pair, 1), False)
        for field in pair:
            self.assertIs(check(base, {k:v for k,v in pair.items() if k != field}, 1), False)
        for bad in (None, [], 1, "1"):
            self.assertIs(check(bad, pair, 1), False)
            self.assertIs(check(base, bad, 1), False)

    def test_exact_millisecond_range(self):
        for value, expected in ((0, False), (1, True), ((1 << 53)-1, True), (1 << 53, False)):
            with self.subTest(value=value):
                self.assertIs(check(dict.fromkeys(MARKET, value), dict.fromkeys(clocks(), value), value), expected)

    def test_repeat_check_preserves_original_times(self):
        market = MARKET | {"market_ms": SCAN-90_000}
        pair = clocks()
        saved = deepcopy((market, pair))
        self.assertIs(check(market, pair, SCAN), True)
        self.assertIs(check(market, pair, SCAN+1), False)
        self.assertEqual((market, pair), saved)


if __name__ == "__main__":
    main()
