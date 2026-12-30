"""Synthetic counterexamples for the independent parser. No archive is opened."""
import hashlib
import runpy
import unittest
from pathlib import Path


K = runpy.run_path(str(Path(__file__).with_name("kline.py")))
SLOT = K["calendar"]()[0]
ROW = ["1753401600", "10.00", "12", "14", "9", "3", "33.00"]


class CheckKlines(unittest.TestCase):
    def test_calendar(self):
        slots = K["calendar"]()
        all_hours = {x for w in slots for x in w.ticks}
        self.assertEqual(len(all_hours), 12504)
        self.assertEqual(7 * len(all_hours), 87528)
        self.assertEqual(K["utc"](slots[-1].start), "2026-11-17T00:00:00Z")
        self.assertEqual(K["utc"](max(all_hours)), "2026-12-27T23:00:00Z")

    def test_decimal_text_and_order(self):
        bar = K["candle"](ROW)
        self.assertEqual((bar.at, bar.opening, bar.closing, bar.high, bar.low,
                          bar.quantity, bar.turnover), (1753401600, *ROW[1:]))
        self.assertTrue(bar.turnover_bounded)

    def test_close_high_switch(self):
        with self.assertRaisesRegex(ValueError, "OHLC"):
            K["candle"]([*ROW[:2], ROW[3], ROW[2], *ROW[4:]])

    def test_quantity_turnover_switch(self):
        self.assertFalse(K["candle"]([*ROW[:5], *reversed(ROW[5:])]).turnover_bounded)

    def test_conflicting_stamp(self):
        with self.assertRaisesRegex(ValueError, "duplicate hour"):
            K["strict_page"]([ROW, [*ROW[:2], "11", *ROW[3:]]], SLOT)

    def test_interior_missing(self):
        later = [str(SLOT.start + 7200), *ROW[1:]]
        available = K["strict_page"]([later, ROW], SLOT)
        self.assertEqual(set(available), {SLOT.start, SLOT.start + 7200})
        self.assertEqual(K["holes"](set(SLOT.ticks[:3]) - set(available)),
                         [["2025-07-25T01:00:00Z", "2025-07-25T01:00:00Z", 1]])

    def test_cutoffs(self):
        for at in (SLOT.start - 3600, SLOT.stop, SLOT.stop + 3600):
            with self.subTest(at=at), self.assertRaisesRegex(ValueError, "outside page"):
                K["strict_page"]([[str(at), *ROW[1:]]], SLOT)
        for at in (SLOT.start, SLOT.stop - 3600):
            self.assertIn(at, K["strict_page"]([[str(at), *ROW[1:]]], SLOT))

    def test_unaligned_or_milliseconds(self):
        for at in (SLOT.start + 1, SLOT.start * 1000):
            with self.subTest(at=at), self.assertRaises(ValueError):
                K["candle"]([str(at), *ROW[1:]])

    def test_bad_number_or_missing_field(self):
        for bad in (ROW[:-1], [*ROW[:-1], "-1"], [*ROW[:-1], float("inf")],
                    [*ROW[:-1], "nan"], [*ROW[:-1], " 2"], [*ROW[:-1], "1_000"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                K["candle"](bad)

    def test_raw_digest(self):
        raw = b'{"code":"200000","data":[]}'
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(K["envelope"](raw, digest), [])
        with self.assertRaisesRegex(ValueError, "changed response bytes"):
            K["envelope"](raw + b'\n', digest)

    def test_error_and_duplicate_key(self):
        for raw in (b'{"code":"400000","data":[]}',
                    b'{"code":"200000","data":[],"data":[]}',
                    b'{"code":"200000","data":null}', b'{"code":"200000","data":[NaN]}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                K["envelope"](raw, hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
