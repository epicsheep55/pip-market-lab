"""Read only the pinned first receipt and the matching sanitized screen."""
from decimal import Decimal
from hashlib import sha256
from json import loads
from math import ceil, floor, inf, nextafter
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
RECEIPTS = HERE.parents[2] / "operator"
FUNCS = runpy.run_path(str(HERE / "expiry.py"))
bracket, collision = FUNCS["bracket"], FUNCS["collision"]


def load(path, digest):
    data = (RECEIPTS / path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Receipt changed")
    return loads(data, parse_float=Decimal)


def verify():
    first = load("First.json", "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517")
    screen = load("screens/17738.json", "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d")
    assert first["cycle"] == screen["cycle"] == 17738
    assert first["published"] == screen["at"]
    assert (first["at"] - screen["at"]) * 1000 == Decimal("113.3919")
    assert ceil(first["at"] * 1000) == first["counts"]["now_ms"]
    assert screen["counts"]["now_ms"] - screen["at"] * 1000 == Decimal("1289.8336")
    assert all("checked_at" not in doc for doc in (first, screen))
    assert first["skipped"] == screen["skipped"] == screen["label_totals"]["safety"] == 3
    assert first["failed"] == screen["failed"] == first["approved"] == screen["row_counts"]["approved"] == 0
    assert sum(first["vote_counts"]) == screen["row_counts"]["ballots"] == 36
    a, b = first["counts"], screen["counts"]
    assert {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)} == {"now_ms"}
    for c in (a, b):
        assert c["requested"] == c["complete"] == c["fresh_until_ms"] == 0
        assert bracket(c["complete"], c["now_ms"], c["fresh_until_ms"]) == ("no_pair", "no_pair")
    assert screen["quote_health"] is False and screen["technical_pass"] is False
    x = 1798600000.0279999
    y = nextafter(x, inf)
    ms = 1798600000028
    assert x < y and x * 1000 == y * 1000 == ms
    assert floor(x * 1000) == ceil(y * 1000) == ms
    assert sum(collision(1798600000000 + i) for i in range(1000)) == 32
    assert bracket(1, ms, ms) == ("fresh", "ambiguous")
    assert bracket(1, ms+1, ms) == ("expired", "ambiguous")
    assert bracket(1, ms+2, ms) == ("expired", "expired")
    assert bracket(1, ms-1, ms) == bracket(1, ms-28, ms-28) == ("fresh", "fresh")
    for missing in ((None, None, None), (1, ms, None), (1, None, ms), (None, ms, ms)):
        assert bracket(*missing) == ("unknown", "unknown")
    for invalid in ((True, ms, ms), (1, ms, 0), (0, ms, ms), (1, -1, ms), (1, 0, ms)):
        assert bracket(*invalid) == ("invalid", "invalid")
    return {"cycle": first["cycle"], "freshness": "no_pair", "synthetic_collisions": 32}


if __name__ == "__main__":
    print(verify())
