"""Synthetic, isolated controls on the predeclared news receipt, never on broker data."""
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
API = run_path(str(HERE / "entry.py"))
parse = API["check_entry"]
allow = API["API"]["TRACKED"]


def record(ident, tags, *, source="fiscal.ai", created="2026-12-30T16:04:01Z", updated=None):
    return dict(id=ident, source=source, created_at=created, updated_at=updated or created,
                symbols=tags)


def packet(rows):
    return deepcopy(API["FIXED"]) | dict(
        orders=0, research_only=True, started="2026-12-30T17:38:00Z",
        clock_seen="2026-12-30T17:38:02.877000000Z", clock_utc="2026-12-30T17:38:02+00:00",
        news_start="2026-12-29T17:38:02Z", news_seen="2026-12-30T17:38:03.072Z",
        news_page={"news": rows, "more": False}, is_open=True, in_window=True,
        quote_start="2026-12-30T17:38:04Z", quote_seen="2026-12-30T17:38:05.000000001Z",
        quote_page={"quotes": {}})


def encoded(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_join():
    # Only the last update controls tags. Changing the publication clock is different.
    first = record(419101, ["AMZN", "AAPL", "GOOG"])
    updated = first | dict(updated_at="2026-12-30T16:04:20Z", symbols=["GOOGL", "SPY", "BRK.B"])
    exact = updated | dict(symbols=["SPY", "BRK.B", "GOOGL", "GOOGL"],
                           updated_at="2026-12-30T16:04:20.000+00:00")
    boundary = record(419102, ["NVDA", "GOOG", "SPY"], source="benzinga",
                      created="2026-12-29T17:38:05.000000001Z")
    stale = record(419103, ["TEVA","GOOGL"], created="2026-12-29T17:38:05Z",
                   updated="2026-12-30T17:38:03.072Z")
    unrelated = record(419104, ["OFFLIST"])
    baseline = packet([first,updated,exact,boundary,stale,unrelated])
    before = deepcopy(baseline)
    observed = parse(encoded(baseline))
    assert baseline == before and observed["envelope_valid"] is True
    assert observed["coverage"] == "complete" and observed["partial"] is False
    assert observed["source_counts"] == {"fiscal.ai":1,"benzinga":1}
    assert observed["received"] == 6 and observed["within_24h"] == 2
    assert observed["older"] == observed["expired_before_quote"] == observed["unrelated"] == 1
    assert observed["exact_repeats"] == observed["superseded"] == 1
    assert observed["selectable"] == ["GOOG","GOOGL","NVDA"] and observed["review_only"] == ["SPY"]
    assert observed["mentions"] == dict.fromkeys(allow,0) | {"GOOG":1,"GOOGL":1,"NVDA":1,"SPY":2}
    assert sum(observed["mentions"].values()) == 5
    assert all(parse(encoded(packet(list(order)))) == observed
               for order in permutations(baseline["news_page"]["news"]))
    conflict = first | {"symbols":["AMZN","AAPL","GOOG","OFFLIST"]}
    held = parse(encoded(packet([first, conflict, updated, boundary])))
    assert held["conflict_ids"] == 1 and held["within_24h"] == 1
    assert held["observed"] == ["GOOG","NVDA"] and held["selectable"] == []
    assert held["coverage"] == "partial"
    return dict(orderings=720, unique_ids=2, duplicate_revisions=1,
                distinct_links=5, primary_symbols=3, disputed_historical_revision=1)


def verify_malformed():
    raw = encoded(packet([record(419105, ["AAPL"])]))
    assert parse(raw)["selectable"] == ["AAPL"]
    rejected = [
        b"", None, True, "{}", b"[]", b"{}" , b"\xff", raw+b"{}", b" " * 2_000_001,
        b"[" * 1200 + b"]" * 1200,
        raw.replace(b'"more":false', b'"more":true,"more":false'),
        raw.replace(b'"orders":0', b'"orders":1,"orders":0'),
        raw.replace(b'"id":419105', b'"id":419106,"id":419105'),
        raw.replace(b'"orders":0', b'"orders":NaN'), raw.replace(b'"orders":0', b'"orders":1e9999'),
        raw.replace(b'"quotes":{}', b'"quotes":{"AAA":{}}'),
        raw.replace(b'"mode":"entry"', b'"mode":"check"'),
        raw.replace(b'"more":false',b'"next_page_token":"NO_ECHO"'),
    ]
    sample = json.loads(raw)
    for field in API["FIXED"]:
        rejected.append(encoded(sample | {field: "NO_ECHO"}))
    for data in rejected:
        out = parse(data)
        assert not out["envelope_valid"] and out["coverage"]=="unavailable"
        assert not out["selectable"] and not out["observed"]
        assert b"NO_ECHO" not in encoded(out) and b"419105" not in encoded(out)
    for field in ("title","url","content","headline","page_token","summary","arbitrary"):
        out = parse(encoded(packet([record(419105,["AAPL"]) | {field:"NO_ECHO"}])))
        assert not out["selectable"] and out["partial"] and out["omitted"]==1
        assert b"NO_ECHO" not in encoded(out) and b"419105" not in encoded(out)
    return dict(malformed_packets=len(rejected), extra_article_fields=7)


def check():
    old = (HERE / "first_metadata.py").read_bytes()
    assert sha256(old).hexdigest()=="0a3ce5f6a5ad69f66d774a677db97663dd4d436f226db2be11201e7db75d488e"
    return dict(synthetic_only=True, joined=verify_join(), invalid=verify_malformed())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
