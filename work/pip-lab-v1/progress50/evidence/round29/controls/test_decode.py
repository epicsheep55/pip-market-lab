"""Synthetic input only. Run directly with Python 3.12 -B -I -S."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).absolute().parent))
try:
    from decode import decode
finally:
    del sys.path[0]


class DocumentTests(unittest.TestCase):
    def reject(self, *documents):
        for i, raw in enumerate(documents):
            with self.subTest(index=i), self.assertRaises(ValueError):
                decode(raw)

    def test_ordinary_json_and_unicode(self):
        raw = ' \t{\n "é" : ["שלום", true, false, null, -4, {}] \r}\n'.encode()
        self.assertEqual(decode(raw), {"é": ["שלום", True, False, None, -4, {}]})
        self.assertEqual(decode(br'{"x":"\ud83d\udca1"}'), {"x": "💡"})
        self.assertEqual(decode(b"{}"), {})

    def test_bytes_only(self):
        self.reject(None, "{}", [], {}, bytearray(b"{}"), memoryview(b"{}"), False)

    def test_single_object(self):
        self.reject(b"", b"   ", b"null", b"[]", b"[{}]", b"false", b"123", b'"text"',
                    b"{}{}", b"{}\n{}", b"{}x", b'{"a":1,}', b"{", b"}")

    def test_invalid_encodings(self):
        self.reject(b"\xef\xbb\xbf{}", "{}".encode("utf-16"), "{}".encode("utf-32"),
                    b'{"x":"\xff"}', b'{"x":"\xc0\x80"}', b'{"x":"\xed\xa0\x80"}')

    def test_document_size_in_bytes(self):
        limit = 1024 * 1024
        data = b'{"x":"' + "é".encode() * ((limit - 8) // 2) + b'"}'
        self.assertEqual(len(data), limit)
        self.assertEqual(len(decode(data)["x"]), (limit - 8) // 2)
        self.reject(data + b" ")

    def test_duplicate_top_level(self):
        self.reject(b'{"x":1,"x":1}', b'{"":null,"":true}')

    def test_nested_duplicates_and_equivalent_spelling(self):
        self.reject(br'{"v":[{"a":{"id":1,"\u0069d":2}}]}',
                    '{"💡":0,"\\ud83d\\udca1":1}'.encode())
        self.assertEqual(decode(b'{"v":[{"id":1},{"id":2}]}'), {"v": [{"id":1}, {"id":2}]})

    def test_integer_boundaries(self):
        n = 9007199254740991
        self.assertEqual(decode(b'{"v":[-9007199254740991,0,9007199254740991]}'),
                         {"v": [-n, 0, n]})
        self.reject(b'{"v":9007199254740992}', b'{"v":-9007199254740992}',
                    b'{"v":' + b"9"*10000 + b"}")

    def test_floats_and_exponents(self):
        for token in (b"1.0", b"-0.0", b"1e0", b"-2E+2", b"1e99999", b"1e-400"):
            self.reject(b'{"x":[' + token + b"]}")
        self.assertEqual(decode(b'{"x":"1.00"}'), {"x": "1.00"})

    def test_nonfinite_numbers(self):
        self.reject(b'{"v":NaN}', b'{"v":Infinity}', b'{"v":-Infinity}')

    def test_controls_in_keys_and_values(self):
        for cp in (0, 9, 10, 13, 31, 127, 133, 159, 0x200B, 0x202E, 0x2066, 0xFEFF):
            char = chr(cp)
            self.reject(json.dumps({char: 1}).encode(),
                        json.dumps({"x": [{"v": char}]}).encode())
        self.reject(b'{"x":"\n"}', b'{"x":"\x00"}', '{"x":"\u200b"}'.encode())

    def test_lone_surrogates(self):
        self.reject(br'{"x":"\ud800"}', br'{"\udfff":1}', br'{"v":["\udc00\ud800"]}')

    def test_container_depth(self):
        def nested(n):
            return b'{"x":' + b"["*n + b"1" + b"]"*n + b"}"
        self.assertIsInstance(decode(nested(63)), dict)
        self.reject(nested(64), nested(12000), b'{"x":'*65 + b"0" + b"}"*65)

    def test_punctuation_inside_strings_does_not_affect_depth(self):
        text = ("[{" * 1024) + '"\\["' + ("\\" * 31) + "}]"
        expected = {text: [text]}
        self.assertEqual(decode(json.dumps(expected).encode()), expected)
        prefix = json.dumps({"text": "\\"}).encode()[:-1]
        self.reject(prefix + b',"v":' + b"["*64 + b"0" + b"]"*64 + b"}")

    def test_error_does_not_echo_content(self):
        for raw in (b'{"private":1,"private":2}', b'{"private":?}', b'{"private":"\xff"}'):
            with self.assertRaises(ValueError) as failure:
                decode(raw)
            self.assertNotIn("private", str(failure.exception))


if __name__ == "__main__":
    unittest.main()
