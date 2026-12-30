"""In-memory controls for the independent replay, including deliberate errors."""

from io import StringIO
import unittest
from unittest.mock import patch

import verify


HEADER = "t,o,h,l,c,q,n,b\n"
GOOD = HEADER + "0,2,4,1,3,0.3,3,0.1\n7200,2,4,1,3,0.3,3,0.1\n"


def example_rows():
    rows = []
    for i in range(36):
        ticks = 1_000 if i < 12 else 1_000_000
        row = [str(i * 300 * ticks), "99", "99", "99", "99", "0",
               str((i + 1) * 300 * ticks - 1), "0", "0", "0", "0", "0"]
        if i in (2, 26):
            row[1:6] = ["2", "4", "2", "4", "0.05"]
            row[7:11] = ["0.1", "1", "0.05", "0.1"]
        if i in (8, 32):
            row[1:6] = ["1", "3", "1", "3", "0.1"]
            row[7:11] = ["0.2", "2", "0", "0"]
        rows.append(row)
    return rows


def fixture(text, rows):
    with patch.dict(verify.WINDOWS, {"TEST": ("1970-01-01T00Z", "1970-01-01T03Z")}), \
         patch.object(verify, "sha256", return_value="fixture"), \
         patch.object(verify, "read_rows", return_value=iter(rows)), \
         patch.object(verify.gzip, "open", return_value=StringIO(text)):
        return verify.replay("TEST")


class ReplayTest(unittest.TestCase):
    def test_silent_slots_and_silent_hour(self):
        result = fixture(GOOD, example_rows())
        self.assertEqual(result["hourly_rows_matched"], 2)
        self.assertEqual(result["zero_trade_hours_excluded"], 1)
        self.assertEqual(result["opens_different_from_first_source_slot"], 2)

    def test_detect_changed_output(self):
        for text in (GOOD.replace("0.3", "0.30000000000000001"), GOOD.replace("7200", "3600"),
                     GOOD.replace(",2,4", ",99,99"), GOOD + "7200,2,4,1,3,0.3,3,0.1\n",
                     HEADER, GOOD.replace("t,o", "o,t")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                fixture(text, example_rows())

    def test_detect_damaged_input(self):
        rows = example_rows()
        rows[5] = rows[4]
        for bad in (rows, example_rows()[:-1], example_rows()[1:], example_rows()[:24]):
            with self.assertRaises(ValueError):
                fixture(GOOD, bad)


if __name__ == "__main__":
    unittest.main()
