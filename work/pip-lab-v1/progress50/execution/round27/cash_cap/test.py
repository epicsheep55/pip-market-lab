"""Python 3.12 -B -I -S test.py. Only synthetic bytes."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

freeze = run_path(str(Path(__file__).with_name("rule.py")))["freeze"]
valid = [
    (b"{}", b"{}"),
    (b'  {"z":2,\n"a": 1 }\t', b'{"a":1,"z":2}'),
    (b'{"a":1,"z":2}', b'{"a":1,"z":2}'),
    (b'{"list":[{"b":null,"a":true},false,2,1]}',
     b'{"list":[{"a":true,"b":null},false,2,1]}'),
    (b'{"raw":18446744073709551615}', b'{"raw":18446744073709551615}'),
    (b'{"n":[0,-1,0.10,1.25e-2,1.0,0.0]}', b'{"n":[0,-1,0.1,0.0125,1.0,0.0]}'),
    ('{"é":"🚀"}'.encode(), br'{"\u00e9":"\ud83d\ude80"}'),
    (br'{"\u00e9":"\ud83d\ude80"}', br'{"\u00e9":"\ud83d\ude80"}'),
    (br'{"s":"\/\u000a"}', br'{"s":"/\n"}'),
]
for raw, expected in valid:
    pair = freeze(raw)
    if pair != (expected, sha256(expected).hexdigest()) or freeze(pair[0]) != pair:
        raise AssertionError("canonical value, digest or idempotence")

invalid = [
    "{}", bytearray(b"{}"), memoryview(b"{}"), None,
    b"", b"null", b"false", b"1", b'"str"', b"[]", b"{}{}", b"{}x", b'{"a":1,}',
    b'\xef\xbb\xbf{}', "{}".encode("utf-16"), "{}".encode("utf-32"),
    b'{"x":"\xff"}', b'{"x":"\x00"}', b'{"x":"\xc0\x80"}',
    b'{"x":0,"x":1}', br'{"x":0,"\u0078":0}', br'{"r":[{"x":2,"x":2}]}',
    br'{"\ud800":1}', br'{"x":["\udfff"]}', br'{"e\u0301":0}', br'{"x":"e\u0301"}',
    br'{"\u00e9":0,"e\u0301":1}', br'{"\ud83d\ude80":1,"\ud83d\ude80":2}',
    b'{"x":' + b"[" * 1500 + b"]" * 1500 + b"}",
]
invalid.extend(b'{"n":' + token + b"}" for token in (
    b"NaN", b"Infinity", b"-Infinity", b"1e999", b"1e-999", b"1.00000000000000001",
    b"9007199254740993.0", b"-0", b"-0.0", b"-0e0", b"+1", b"01",
))
for index, raw in enumerate(invalid):
    try:
        freeze(raw)
    except ValueError:
        continue
    raise AssertionError(f"accepted invalid case {index}")
print(len(valid), "canonical cases,", len(invalid), "rejections,",
      len(valid) + len(invalid), "total passed")
