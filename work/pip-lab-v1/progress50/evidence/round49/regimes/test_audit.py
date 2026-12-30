"""Invented byte strings only. There are no observation files or historical records."""
import json
from pathlib import Path
from runpy import run_path
import unittest


reader = run_path(str(Path(__file__).with_name("audit.py")))
decode = reader["decode"]


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def clock(token, field=b"at"):
    return b'[{"' + field + b'":' + token + b"}]"


class SyntheticRows(unittest.TestCase):
    def test_fractional_seconds_preserved(self):
        raw = b'[{"at":5000.125,"migration_at":4910.126},{"at":2000000000.000001,"migration_at":1999999999.999999}]'
        rows = decode(raw)
        self.assertEqual(packed(rows), raw)
        for row in rows:
            self.assertIs(type(row["at"]), float)
            self.assertIs(type(row["migration_at"]), float)

    def test_integer_and_decimal_types(self):
        row = decode(b'[{"at":1000,"migration_at":910.0,"i":0,"flag":false,"other":null}]')[0]
        self.assertIs(type(row["at"]), int)
        self.assertIs(type(row["migration_at"]), float)
        self.assertIs(row["flag"], False)
        self.assertIsNone(row["other"])
        self.assertEqual(decode(clock(b"18446744073709551615"))[0]["at"], 2**64 - 1)

    def test_reject_non_rows_and_additional_documents(self):
        for wire in (b"{}", b"null", b"true", b"1", b'"a"', b"[1]", b"[null]", b"[false]",
                     b"[[]]", b'[{},"note"]', b"[{}] [{}]", b"[{}],", b"[{]", b"[{}] suffix"):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                decode(wire)

    def test_immutable_bytes(self):
        for value in (None, b"", "[{}]", [{}], bytearray(b"[{}]"), memoryview(b"[{}]")):
            with self.subTest(kind=type(value)), self.assertRaises(ValueError):
                decode(value)

    def test_duplicate_keys_including_escaped_and_nested(self):
        for wire in (b'[{"at":1,"at":2}]', b'[{"at":1,"\\u0061t":1}]',
                     b'[{"inner":[{"a":0,"a":0}]}]', b'[{"x":[],"x":{}}]'):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                decode(wire)

    def test_no_scientific_or_non_numeric_clocks(self):
        for field in (b"at", b"migration_at"):
            for token in (b'"+3"', b'"1e3"', b'"1.0"', b'"-0"', b"1e3", b"1E-6",
                          b"true", b"false", b"{}", b"[]"):
                with self.subTest(field=field, token=token), self.assertRaises(ValueError):
                    decode(clock(token, field))

    def test_null_migration_only(self):
        self.assertEqual(decode(clock(b"null", b"migration_at")), [{"migration_at": None}])
        with self.assertRaises(ValueError):
            decode(clock(b"null"))

    def test_fractional_values_only_in_clock_fields(self):
        for token in (b"1.1", b"1.0", b"[0.125]", b'{"other":0.25}'):
            with self.assertRaises(ValueError):
                decode(clock(token, b"other"))
        for token in (b"1.00", b"1.20"):
            with self.assertRaises(ValueError):
                decode(clock(token))
        self.assertEqual(decode(clock(b"0.000001"))[0]["at"], 0.000001)

    def test_noncanonical_or_nonfinite_anywhere(self):
        for token in (b"-0", b"-0.0", b"-0.000", b"+3", b"01", b".5", b"1.", b"NaN",
                      b"Infinity", b"-Infinity", b"-1E+500", b"0e0", b"9"*21, b"1."+b"0"*65):
            with self.subTest(token=token), self.assertRaises(ValueError):
                decode(clock(token, b"other"))

    def test_rounding_away_a_digit_fails(self):
        for token in (b"1000.0000000000000001", b"2000000000.00000001",
                      b"9007199254740993.0", b"1.234567890123456789"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                decode(clock(token))

    def test_bad_encodings_and_hidden_characters(self):
        for wire in (b'\xef\xbb\xbf[{}]', "[{}]".encode("utf-16"), "[{}]".encode("utf-32"),
                     b'[{"k":"\xff"}]', b'[{"x":"\\ud800"}]', b'[{"\\udead":0}]',
                     b'[{"x":"\\u0000"}]', b'[{"x":"\\u202e"}]', b'[{"x":"e\\u0301"}]'):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                decode(wire)

    def test_depth_and_escaped_delimiters(self):
        value = "[" * 30 + '"\\' + "}" * 30 + " · test"
        self.assertEqual(decode(packed([{"text":value}])), [{"text":value}])
        exact = reader["MAX_DEPTH"] - 2
        decode(clock(b"["*exact + b"1" + b"]"*exact, b"nested"))
        for depth in (exact + 1, 10000):
            with self.assertRaises(ValueError):
                decode(clock(b"["*depth + b"1" + b"]"*depth, b"nested"))

    def test_byte_and_object_limits(self):
        wire = b"[{}]".ljust(reader["MAX_BYTES"])
        self.assertEqual(decode(wire), [{}])
        for bad in (wire + b" ", packed([{}] * (reader["MAX_ITEMS"] + 1)),
                    packed([{str(i): 1 for i in range(reader["MAX_KEYS"] + 1)}]),
                    packed([{"x" * (reader["MAX_KEY"] + 1): 1}]),
                    packed([{"v":"x" * (reader["MAX_STRING"] + 1)}]),
                    packed([{"v":[0]*2048} for _ in range(32)])):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_errors_do_not_echo_input(self):
        with self.assertRaises(ValueError) as caught:
            decode(b'[{"at":"synthetic_marker"}]')
        self.assertNotIn("synthetic_marker", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
