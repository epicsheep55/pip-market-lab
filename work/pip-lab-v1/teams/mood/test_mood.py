"""Run in this directory with py -3 -B -m unittest -v."""

import csv
import unittest

from mood import CSV, DAY, HERE, SOURCE, load_daily, midnight, prior_day, validated_rows


class TestMood(unittest.TestCase):
    def test_csv_round_trip(self):
        data = load_daily()
        with CSV.open(encoding="ascii", newline="") as stream:
            reader = csv.reader(stream)
            self.assertEqual(next(reader), ["t", "value"])
            pairs = [(int(t), int(v)) for t, v in reader]
        self.assertEqual(pairs, sorted(data.items()))
        self.assertEqual(len(pairs), 882)
        self.assertEqual(pairs[0][0], midnight("2024-07-01"))
        self.assertEqual(pairs[-1][0], midnight("2026-11-30"))

    def test_lag_and_gap(self):
        data = load_daily()
        gap = midnight("2024-10-26")
        self.assertEqual(prior_day(data, gap + DAY - 1), data[gap - DAY])
        self.assertIsNone(prior_day(data, gap + DAY))
        self.assertEqual(prior_day(data, gap + 2 * DAY), data[gap + DAY])
        self.assertIsNone(prior_day(data, min(data)))
        self.assertIsNone(prior_day(data, max(data) + 2 * DAY))
        self.assertEqual(prior_day({gap: 0}, gap + DAY), 0)

    def test_tampered_raw(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            validated_rows((HERE / SOURCE["raw_file"]).read_bytes() + b" ")
