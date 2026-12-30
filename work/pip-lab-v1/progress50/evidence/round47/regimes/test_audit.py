"""Synthetic parsing checks only. No collected observations or outside fixtures."""
import json
from pathlib import Path
from runpy import run_path
import unittest


module = run_path(str(Path(__file__).with_name("audit.py")))
decode = module["decode"]


def example():
    # Numeric and text types from the lab's earlier synthetic handoff.
    screen = dict(at=1000, migration_at=910, migration_source="Solana finalized · PumpSwap",
                  buy=dict(input_raw=500000, minimum_raw=993, slippage_bps=74, at=940),
                  sale=dict(input_raw=993, output_raw=490000, at=952, impact_pct="-0.001"))
    handoff = dict(screen=screen, source="https://api.jup.ag/swap/v2/order",
                   missing=dict(buy=None, sale=None), receipts={})
    terms = dict(rent=1000, principal=500000, entry_fees=dict(network=500, priority=100,
                                                              setup=0, other=0))
    fee = dict(terms=terms, validated_at=1000, expires_at=1010)
    body = dict(rows=[], selected=None, handoff=handoff, fee_packet=fee, review_at=1000,
                summary=dict(verified_trades=0, live_authority=False))
    return dict(mode="synthetic-only", body=body, independent={})


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def insert(token):
    return pack(example()).replace(b'"selected":null', b'"selected":' + token)


class SyntheticDecoder(unittest.TestCase):
    def test_original_types_and_precision(self):
        expected = example()
        record = decode(pack(expected))
        self.assertEqual(record, expected)
        self.assertEqual(pack(record), pack(expected))
        self.assertIs(type(record["body"]["review_at"]), int)
        self.assertIs(record["body"]["summary"]["live_authority"], False)
        self.assertIs(type(record["body"]["handoff"]["screen"]["sale"]["impact_pct"]), str)
        self.assertEqual(decode(json.dumps(expected).encode("ascii")), expected)

    def test_numeric_round_trip(self):
        for token, expected in ((b"18446744073709551615", 2**64 - 1), (b"909.999", 909.999),
                                (b"1000.0", 1000.0), (b"-0.001", -0.001), (b"1e-4", 0.0001)):
            value = decode(insert(token))["body"]["selected"]
            self.assertEqual(value, expected)
            self.assertIs(type(value), type(expected))

    def test_immutable_bytes_only(self):
        wire = pack(example())
        for bad in (None, wire.decode(), example(), memoryview(wire), bytearray(wire), b"", b" "):
            with self.subTest(kind=type(bad)), self.assertRaises(ValueError):
                decode(bad)

    def test_exact_root_body_and_independent(self):
        for path in ((), ("body",)):
            packet = example()
            section = packet if not path else packet["body"]
            for key in list(section):
                old = section.pop(key)
                with self.subTest(key=key), self.assertRaises(ValueError):
                    decode(pack(packet))
                section[key] = old
            section["annotation"] = "disallowed"
            with self.assertRaises(ValueError):
                decode(pack(packet))
        for key in ("independent", "body"):
            for value in (False, 1, None, "test", []):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    decode(pack(dict(example(), **{key:value})))

    def test_mode_is_exact(self):
        for mode in ("synthetic", "retained", "Synthetic-only", "synthetic-only ", None, True):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                decode(pack(dict(example(), mode=mode)))

    def test_duplicate_keys_even_escaped_or_nested(self):
        wire = pack(example())
        for bad in (wire.replace(b'{"mode"', b'{"mode":"synthetic-only","mode"', 1),
                    wire.replace(b'"rows":[]', b'"rows":[],"r\\u006fws":[]'),
                    insert(b'[{"a":1,"a":2}]'),
                    wire.replace(b'"independent":{}', b'"independent":{"x":0,"x":0}')):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_nonfinite_unsafe_and_oversized_numbers(self):
        for bad in (b"NaN", b"Infinity", b"-Infinity", b"1e500", b"1e-500", b"-0", b"-0.0",
                    b"1.00000000000000000001", b"9"*21, b"0."+b"0"*70):
            with self.subTest(token=bad), self.assertRaises(ValueError):
                decode(insert(bad))

    def test_invalid_unicode_and_encoding(self):
        wire = pack(example())
        for bad in (b"\xef\xbb\xbf" + wire, wire.decode().encode("utf-16"),
                    insert(b'"\xff"'), insert(b'"\\ud800"'), insert(b'{"\\udcff":1}'),
                    insert(b'"\\u0000"'), insert(b'"\\u202e"'), insert(b'"e\\u0301"')):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_size_limit(self):
        wire = pack(example()).ljust(module["MAX_BYTES"])
        self.assertEqual(decode(wire), example())
        with self.assertRaises(ValueError):
            decode(wire + b" ")

    def test_exact_nesting_limit_and_escaped_delimiters(self):
        n = module["MAX_DEPTH"] - 2
        decode(insert(b"["*n + b"0" + b"]"*n))
        for depth in (n + 1, 10000):
            with self.assertRaises(ValueError):
                decode(insert(b"["*depth + b"0" + b"]"*depth))
        text = ('['*100 + '"\\' + "}"*100)
        self.assertEqual(decode(insert(pack(text)))["body"]["selected"], text)

    def test_container_and_text_limits(self):
        for value in ([1] * (module["MAX_ITEMS"] + 1), {str(i): i for i in range(module["MAX_KEYS"] + 1)},
                      "a" * (module["MAX_TEXT"] + 1), {"b" * (module["MAX_NAME"] + 1): 0},
                      [[1]*1024 for _ in range(16)]):
            with self.assertRaises(ValueError):
                decode(insert(pack(value)))

    def test_invalid_or_multiple_json_documents(self):
        wire = pack(example())
        for bad in (wire + wire, b"[]", b"null", b"1", wire[:-1], wire[:-1] + b"]", insert(b"01")):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_error_does_not_echo_input(self):
        with self.assertRaises(ValueError) as error:
            decode(pack(dict(example(), mode="arbitrary_test_marker")))
        self.assertNotIn("arbitrary_test_marker", str(error.exception))


if __name__ == "__main__":
    unittest.main()
