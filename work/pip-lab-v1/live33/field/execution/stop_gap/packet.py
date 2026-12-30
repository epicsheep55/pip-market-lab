"""PIP-332. Clock-only reconciliation of the twelve sealed sanitized receipts."""
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path

OP = Path(__file__).resolve().parents[3] / "operator"
IDS = range(17738, 17750)
FIRST = "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517"
PACKET = "832394ea68ddbbc713307f7e4fe5635c5081f89c81709df4ab9f91d0fed2f228"


def read_bounds(ms):
    # N=ceil(round(t*1000)). Include half a product ULP on either side.
    assert type(ms) is int and ms > 0
    err = Fraction(math.ulp(float(ms))) / 2
    assert err == Fraction(1, 8192)
    return ms - 1 - err, ms + err


def margin(counts, checked_ms):
    # A zero in this packet denotes an empty set, never a deadline at epoch zero.
    deadline = counts["fresh_until_ms"]
    if counts["complete"] == 0:
        assert deadline == 0
        return None
    assert deadline > 0
    delta = deadline - checked_ms
    return "current" if delta >= 1 else "expired" if delta <= -2 else "ambiguous"


def check():
    first_bytes = (OP / "First.json").read_bytes()
    packet = [(OP / "screens" / f"{cycle}.json").read_bytes() for cycle in IDS]
    assert sha256(first_bytes).hexdigest() == FIRST
    assert sha256(b"".join(packet)).hexdigest() == PACKET
    first, rows = json.loads(first_bytes), list(map(json.loads, packet))
    assert [r["cycle"] for r in rows] == list(IDS)
    assert first["cycle"] == rows[0]["cycle"] and first["published"] == rows[0]["at"]
    assert {k: v for k, v in first["counts"].items() if k != "now_ms"} == {
        k: v for k, v in rows[0]["counts"].items() if k != "now_ms"}
    assert read_bounds(first["counts"]["now_ms"])[1] < read_bounds(rows[0]["counts"]["now_ms"])[0]
    assert first["published"] <= first["at"] and margin(first["counts"], first["counts"]["now_ms"]) is None

    current, carried, reread = [], [], []
    delays, requests, skips = [], 0, 0
    for i, r in enumerate(rows):
        c = r["counts"]
        assert c["holds"] == 0 and r["projected"] is True
        assert r["row_counts"]["matched"] == c["candidates"] == c["requested"] + r["skipped"]
        assert c["requested"] == r["failed"] + c["complete"]
        requests += c["requested"]
        skips += r["skipped"]
        published = Fraction(r["at"]) * 1000
        lower, upper = read_bounds(c["now_ms"])
        assert published < lower
        delays.append((lower - published, upper - published))
        # No complete row exists to carry forward. Do not impute expiry or an age.
        assert c["complete"] == 0 and r["quote_health"] is False
        assert r["row_counts"].get("fresh_rows", 0) == 0
        assert margin(c, c["now_ms"]) is None
        current.append(0)
        if i + 1 < len(rows):
            nxt = rows[i + 1]
            publication = Fraction(nxt["at"]) * 1000
            assert upper < publication < read_bounds(nxt["counts"]["now_ms"])[0]
            assert margin(c, math.ceil(publication)) is None
            assert margin(c, nxt["counts"]["now_ms"]) is None
            carried.append(0)
            reread.append(0)
    assert (requests, skips) == (9, 22)
    assert (len(current), len(carried), len(reread)) == (12, 11, 11)
    return dict(first_cycle=IDS.start, last_cycle=IDS.stop-1, first_counted_once=True,
                requested=requests, failed=requests, skipped=skips, complete=0,
                current_at_read=current, current_at_next_publication=carried,
                current_at_next_read=reread, last_successor="outside packet",
                measurable_quote_margins=0, quote_margin_ms=None, observed_expiries=0,
                publication_to_read_outer_us=[math.floor(min(d[0] for d in delays) * 1000),
                                              math.ceil(max(d[1] for d in delays) * 1000)])


if __name__ == "__main__":
    print(json.dumps(check(), separators=(",", ":")))
