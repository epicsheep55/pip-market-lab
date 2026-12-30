"""Closed aggregate counterexample. Never return listing labels or identifiers."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "dataset/first/rows.jsonl": "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "opportunity/first/rows.jsonl": "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b",
}


def proof():
    checks = 0
    def check(ok):
        nonlocal checks
        if not ok:
            raise ValueError("closed aggregate changed")
        checks += 1

    markets = []
    for path, digest in SOURCES.items():
        raw = (ROOT / path).read_bytes()
        check(sha256(raw).hexdigest() == digest)
        rows = [json.loads(line) for line in raw.splitlines()]
        by_code = {r["symbol"]: (r["country"], r["venue"], r["kind"]) for r in rows}
        check(len(rows) == len(by_code) and all(type(s) is str and s.strip() for s in by_code))
        markets.append(by_code)
    left, right = markets
    common = left.keys() & right.keys()
    check(len(common) == 93)
    check(all(left[s][:2] != right[s][:2] for s in common))
    pairs = Counter((left[s][2], right[s][2]) for s in common)
    check(pairs == {("common", "common"): 54, ("unknown", "common"): 23,
                    ("adr", "common"): 10, ("fund", "common"): 6})
    unknown = sum(n for k, n in pairs.items() if "unknown" in k)
    unlike = sum(n for (a, b), n in pairs.items() if a != b and "unknown" not in (a, b))
    same = sum(n for (a, b), n in pairs.items() if a == b and a != "unknown")
    check(same + unlike + unknown == len(common))
    return dict(checks=checks, shared_ticker_strings=len(common), separate_listings=2*len(common),
                unlike_known_kinds=unlike, adr_vs_common=pairs["adr", "common"],
                fund_vs_common=pairs["fund", "common"], unknown_kind=unknown, matching_known_kinds=same,
                differing_labels_including_unknown=unlike+unknown, issuer_count=None,
                limits="Exact ticker matches across the two snapshots. A matching instrument kind "
                       "cannot establish company identity. Unknown kinds remain unresolved.")
