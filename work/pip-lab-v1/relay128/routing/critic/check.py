"""Independent PIP-441 review-key count. Read only the bounded, anonymous sample."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


def check():
    source = Path(__file__).resolve().parents[3] / "progress50/steps/amounts/Rows.json"
    with source.open("rb") as stream:
        raw = stream.read(110491)
    if sha256(raw).hexdigest() != "ec8aaa1600c010c3cf888a6855e4b3c50193b5e047fc221514ddf50736ad599d":
        raise ValueError("Closed projection changed")
    rows = json.loads(raw, parse_float=Decimal)
    if [r["i"] for r in rows] != list(range(151)):
        raise ValueError("Unexpected review indices")
    fields = set("""amount asset at back band base ceiling confirmed covered cycle dex exit_skipped
        fee i impact_kind inferred macro macro_reason migration migration_at pool principal quote
        quote_reason route_also rug same_mint same_pool side source threshold veto""".split())
    if any(set(r) != fields for r in rows):
        raise ValueError("Reassess which request details the projection retains")

    def group(*key):
        keys = [tuple(r[k] for k in key) for r in rows]
        if any(None in values for values in keys):
            raise ValueError(f"Missing field in {key}")
        return Counter(keys)

    market = ("asset", "pool", "base")
    cycles = group("cycle")
    if len(group("cycle", "asset")) != len(rows):
        raise ValueError("Projection failed its cycle and asset uniqueness condition")
    counts = {
        "cycles": len(cycles),
        "markets": len(group(*market)),
        "market_principal": len(group(*market, "principal")),
        "cycle_market": len(group("cycle", *market)),
        "cycle_market_principal": len(group("cycle", *market, "principal")),
        "at_cycle_market_principal": len(group("at", "cycle", *market, "principal")),
        "timestamps": len(group("at")),
    }
    if counts != dict(cycles=60, markets=25, market_principal=37, cycle_market=151,
                      cycle_market_principal=151, at_cycle_market_principal=151, timestamps=149):
        raise ValueError(counts)
    if Counter(cycles.values()) != {1: 7, 2: 15, 3: 38}:
        raise ValueError("Cycle distribution changed")
    times = group("at")
    if [r["i"] for r in rows if times[r["at"],] > 1] != [77, 78, 93, 94]:
        raise ValueError("Unexpected timestamp collisions")
    for a, b in ((rows[77], rows[78]), (rows[93], rows[94])):
        if (a["at"] != b["at"] or a["cycle"] != b["cycle"] or a["base"] != b["base"]
                or a["base"] != "SOL" or a["principal"] != b["principal"] or a["principal"] != 500000
                or a["asset"] == b["asset"] or a["pool"] == b["pool"]
                or {a["quote_reason"], b["quote_reason"]} != {"impact", "safety"}):
            raise ValueError("Timestamp counterexample failed")
    a, b = rows[139], rows[143]
    if (any(a[k] != b[k] for k in (*market, "principal")) or a["principal"] != 820000
            or (a["cycle"], b["cycle"]) != (17542, 17543)
            or a["quote_reason"] != "verified" or b["quote_reason"] != "impact"
            or not b["exit_skipped"]):
        raise ValueError("Adjacent-cycle counterexample failed")
    skips = Counter(r["principal"] for r in rows if r["exit_skipped"])
    if (skips != {500000: 5, 750000: 1, 820000: 1}
            or sum(r["quote_reason"] == "safety" for r in rows) != 107
            or sum(r["quote"] for r in rows) != 1
            or sum(r["amount"] is None and r["back"] is None for r in rows) != 150):
        raise ValueError("Outcome counts changed")
    return counts


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
