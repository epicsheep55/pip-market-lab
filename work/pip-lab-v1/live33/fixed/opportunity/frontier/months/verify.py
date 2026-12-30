"""Read only the anonymous PIP-414 projection and the sealed later cycle totals."""
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[5]
OLD = LAB / "progress50/steps/amounts"
NEW = LAB / "live33"
START = int(datetime(2026, 12, 30, 1, tzinfo=UTC).timestamp())
END = START + 1800
FACTS = "dex source confirmed same_mint same_pool covered".split()
FLAGS = FACTS + "migration rug macro veto quote route_also exit_skipped".split()


def read(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest
    return json.loads(data, parse_float=Decimal)


def matched(row):
    t = row["migration_at"]
    return (all(row[k] for k in FACTS) and row["asset"] != row["pool"]
            and t is not None and 0 <= row["at"] - t <= 90)


def count(rows):
    market = [r for r in rows if matched(r)]
    preliminary = [r for r in market if r["migration"] and r["rug"]]
    priced = [r for r in preliminary if r["quote"]]
    return dict(reviews=len(rows), pumpswap=sum(r["dex"] for r in rows),
                matched=len(market), migration_and_rug=len(preliminary),
                summary=len(priced), macro_clear=sum(r["macro"] and not r["veto"] for r in priced),
                status=dict(Counter(r["quote_reason"] for r in rows)),
                macro_reason=dict(Counter(r["macro_reason"] for r in rows)))


def verify():
    agreement = read(OLD / "Agreement.json", "1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb")
    assert agreement["agree"] is True
    rows = read(OLD / "Rows.json", agreement["projection"])
    assert len(rows) == 151 and [r["i"] for r in rows] == list(range(151))
    assert all(set(r) == set(rows[0]) and all(type(r[k]) is bool for k in FLAGS) for r in rows)
    assert all(type(r[k]) is int and r[k] > 0 for r in rows for k in ("asset", "pool", "cycle"))
    assert all(START <= r["at"] < END for r in rows)
    assert 0 <= rows[0]["at"] - START <= 90 and 0 < END - rows[-1]["at"] <= 90
    gaps = [b["at"] - a["at"] for a, b in zip(rows, rows[1:])]
    cycles = [r["cycle"] for r in rows]
    assert 0 <= min(gaps) <= max(gaps) <= 120 and cycles == sorted(cycles)
    assert sorted(set(cycles)) == list(range(17486, 17546))
    assert Counter(Counter(cycles).values()) == {1: 7, 2: 15, 3: 38}
    assert len({(r["cycle"], r["asset"]) for r in rows}) == len(rows)

    visits = {}
    for r in rows:
        assert r["asset"] != r["pool"]
        visits.setdefault((r["asset"], r["pool"]), []).append(r)
        assert r["migration"] == matched(r)
        assert r["veto"] and not r["macro"] and r["macro_reason"] == r["inferred"]
        assert r["quote"] == (r["quote_reason"] == "verified")
        assert not r["rug"] or matched(r)
        assert not r["quote"] or r["rug"]
    first = [v[0] for v in visits.values()]
    repeats = [r for v in visits.values() for r in v[1:]]
    assert len({a for a, p in visits}) == len({p for a, p in visits}) == len(first) == 25
    assert len(repeats) == 126 and sum(len(v) > 1 for v in visits.values()) == 18
    assert len({(r["asset"], r["pool"], r["base"]) for r in rows}) == len(first)
    assert sum(r["migration_at"] is None for r in rows) == 16
    assert sum(r["exit_skipped"] for r in rows) == 7
    assert sum(r["route_also"] and r["quote_reason"] == "impact" for r in rows) == 16
    all_reviews = count(rows)
    assert all_reviews["status"] == dict(safety=107, no_sale=10, impact=23, wrong_pool=5,
                                         extra_asset=4, bridge=1, verified=1)
    assert all_reviews["macro_reason"] == dict(route_safety=105, migration=2, route_no_sale=10,
        route_impact=23, route_wrong_pool=5, route_extra_asset=4, route_bridge=1, cost=1)
    assert Counter((r["dex"], matched(r), r["rug"]) for r in rows) == {
        (False, False, False): 14, (True, False, False): 2,
        (True, True, False): 101, (True, True, True): 34}
    assert all(r["macro_reason"] == ("migration" if r["dex"] and not matched(r) else
               "cost" if r["quote"] else "route_" + r["quote_reason"]) for r in rows)
    assert count(first)["summary"] == 0 and count(repeats)["summary"] == 1

    only = [v for v in visits.values() if all(r["quote_reason"] == "safety" for r in v)]
    always = [v for v in only if all(r["migration"] for r in v)]
    never = [v for v in only if not any(r["migration"] for r in v)]
    assert len(always) + len(never) == len(only)
    safety_only = dict(markets=len(only), reviews=sum(map(len, only)),
        migration_always=len(always), migration_always_reviews=sum(map(len, always)),
        migration_never=len(never), migration_never_reviews=sum(map(len, never)),
        at_least_two_visits=sum(len(v) >= 2 for v in only),
        at_least_two_revisits=sum(len(v) >= 3 for v in only),
        migration_always_at_least_two_visits=sum(len(v) >= 2 for v in always),
        migration_always_at_least_two_revisits=sum(len(v) >= 3 for v in always))
    assert tuple(safety_only.values()) == (17, 101, 8, 85, 9, 16, 11, 8, 7, 7)
    mixed = [v for v in visits.values() if 0 < sum(r["quote_reason"] == "safety" for r in v) < len(v)]
    mixed_safety = sum(r["quote_reason"] == "safety" for v in mixed for r in v)
    assert len(mixed) == 4 and mixed_safety + safety_only["reviews"] == all_reviews["status"]["safety"]

    later = read(NEW / "field/dataset/Receipt.json", "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f")
    assert later["scope"] == "final" and later["aggregate_complete"]
    assert later["individual_identities_recomputed"] is False
    assert later["cycles"] == list(range(17738, 17750))
    screens = []
    for c in later["cycles"]:
        name = f"screens/{c}.json"
        s = read(NEW / "operator" / name, later["files"][name])
        assert s["cycle"] == c > cycles[-1] and s["at"] > END
        assert "asset" not in s and "pool" not in s and "rows" not in s
        screens.append(s)
    assert sum(s["counts"]["candidates"] for s in screens) == later["totals"]["reference"] == 31
    return dict(interval_utc=["2026-12-30T01:00:00Z", "2026-12-30T01:30:00Z"],
                cycles=[cycles[0], cycles[-1]], max_gap_seconds=str(max(gaps)),
                all_reviews=all_reviews, first_market_reviews=count(first), revisits=count(repeats),
                returning_markets=sum(len(v) > 1 for v in visits.values()),
                safety_only=safety_only, mixed_safety_markets=len(mixed), mixed_safety_reviews=mixed_safety,
                missing_migration_times=sum(r["migration_at"] is None for r in rows),
                paired_raw_price_receipts=None, chart_evidence=None, trade_evidence=None,
                risk_report_presence=None, later_aggregate_reviews=later["totals"]["reference"],
                cross_sample_identity=None)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
