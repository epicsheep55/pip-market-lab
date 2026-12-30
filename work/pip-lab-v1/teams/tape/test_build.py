"""Local unit tests and low-memory cross-checks of the published quality ledger."""
import csv
import gzip
import json
import unittest
from collections import Counter
from decimal import Decimal

import build


def sample(index, traded=True, unit=1000):
    start = index * 300
    row = [str(start * unit), "6.1", "6.2", "6.0", "6.1", "1", str((start + 300) * unit - 1),
           "6.10000001", "3", "0.5", "3.05000001", "0"]
    if not traded:
        row[1:6] = ["999", "999", "999", "999", "0"]
        row[7:11] = ["0"] * 4
    return row


class Cases(unittest.TestCase):
    def test_dual_units(self):
        for unit in (1000, 1000000):
            t, data, error = build.parse(sample(8, unit=unit), unit, 0, 3600)
            self.assertEqual((t, data[4], error), (2400, Decimal("6.10000001"), ""))

    def test_ignore_inactive_and_keep_exact_decimals(self):
        active = {2, 10}
        slots = [build.parse(sample(i, i in active), 1000, 0, 3600) for i in range(12)]
        q, row = build.aggregate(0, slots)
        self.assertEqual(q, ("sparse", 12, 2, 10, 50, 1028, 0))
        self.assertEqual(row, [0, "6.1", "6.2", "6.0", "6.1", "12.20000002", 6, "6.10000002"])

    def test_reject_empty_missing_or_bad(self):
        slots = [build.parse(sample(i, False), 1000, 0, 3600) for i in range(12)]
        q, row = build.aggregate(0, slots)
        self.assertEqual((q[0], row), ("inactive", None))
        slots[1] = build.parse(sample(1), 1000, 0, 3600)
        q, row = build.aggregate(0, slots[:-1])
        self.assertEqual((q[0], row), ("missing", None))
        for index, value in ((1, "NaN"), (1, "7"), (8, "-1"), (6, "100"), (10, "7"), (7, "0")):
            bad = sample(3)
            bad[index] = value
            slots[3] = build.parse(bad, 1000, 0, 3600)
            q, row = build.aggregate(0, slots)
            self.assertEqual((q[0], row), ("invalid", None))
        for ts in ("?", "15000", "3600000", "1"):
            bad = sample(0)
            bad[0] = ts
            with self.assertRaises(ValueError):
                build.parse(bad, 1000, 0, 3600)

    def test_manifest_and_full_ledger(self):
        p = build.OUT
        for line in (p / "SHA256SUMS").read_text("ascii").splitlines():
            checksum, path = line.split()
            self.assertEqual(build.sha256(p / path), checksum)
        snapshot = json.loads((p / "summary.json").read_text("ascii"))
        with gzip.open(p / "quality.csv.gz", "rt", encoding="ascii") as quality:
            reader = csv.reader(quality)
            self.assertEqual(next(reader), build.QUAL_FIELDS)
            for symbol in build.SYMBOLS:
                summary = snapshot["symbols"][symbol]
                totals = Counter()
                ids = 0
                with gzip.open(p / f"{symbol}.csv.gz", "rt", encoding="ascii") as f:
                    bars = csv.reader(f)
                    self.assertEqual(next(bars), build.BAR_FIELDS)
                    for time in range(build.START, build.STOP, 3600):
                        s, ts, status, slots, active, first, last, mask, invalid = next(reader)
                        totals[status] += 1
                        self.assertEqual((s, int(ts), invalid), (symbol, time, "0"))
                        mask = int(mask)
                        self.assertEqual(mask.bit_count(), int(active))
                        self.assertLess(mask, 4096)
                        if status in ("ok", "sparse"):
                            self.assertEqual((int(next(bars)[0]), slots), (time, "12"))
                            self.assertEqual(int(first), ((mask & -mask).bit_length() - 1) * 5)
                            self.assertEqual(int(last), (mask.bit_length() - 1) * 5)
                            self.assertEqual(status == "ok", mask == 4095)
                            ids += 1
                        else:
                            self.assertEqual((mask, first, last), (0, "", ""))
                            self.assertEqual(int(slots), 12 if status == "inactive" else 0)
                    self.assertIsNone(next(bars, None))
                self.assertEqual(ids, summary["retained_hours"])
                self.assertEqual(totals, Counter(summary["hours"]))
            self.assertIsNone(next(reader, None))


if __name__ == "__main__":
    unittest.main()
