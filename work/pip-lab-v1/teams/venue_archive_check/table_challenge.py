"""In-memory examples with a genuine gap at hour one."""
import runpy
import unittest
from pathlib import Path


compare = runpy.run_path(str(Path(__file__).with_name("table.py")))["compare"]
HEADER = ("pair", "hour", "open", "close")
ROWS = [("A", "0", "1.00", "1.25"), ("A", "2", "2", "3")]
TABLE = b'pair,hour,open,close\nA,0,1.00,1.25\nA,2,2,3\n'


class TableTests(unittest.TestCase):
    def test_valid_gap(self):
        self.assertEqual(compare(TABLE, HEADER, iter(ROWS), "\n")["n_records"], 2)

    def test_inserted_gap_price(self):
        with self.assertRaisesRegex(ValueError, "record 2 differs"):
            compare(TABLE.replace(b"A,2,", b"A,1,1.25,1.25\nA,2,"), HEADER, ROWS, "\n")

    def test_changed_precision(self):
        with self.assertRaisesRegex(ValueError, "differs in open"):
            compare(TABLE.replace(b"1.00", b"1.0"), HEADER, ROWS, "\n")

    def test_changed_format(self):
        for bad in (TABLE.replace(b"\n", b"\r\n"), TABLE[:-1], TABLE.replace(b"1.00", b'"1.00"')):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "byte mismatch"):
                compare(bad, HEADER, ROWS, "\n")

    def test_changed_keys(self):
        for bad in (TABLE.replace(b"open", b"op"), TABLE.split(b"A,2")[0], TABLE+b"A,3,3,4\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compare(bad, HEADER, ROWS, "\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
