"""Closed projection only. No collector, candidate identity or ballot reconstruction."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[4]
SOURCE = LAB / "progress50/steps/amounts"
SECOND = LAB / "progress50/evidence/round56"
AGREE = "1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb"
VERIFY = "438d8f869f29b79c0ba33277efa9ad884e79e4de262cfc0ea4dfc3db575f1fb4"
FLAGS = "confirmed covered dex exit_skipped macro migration quote route_also rug same_mint same_pool source veto".split()
TEXT = "band base impact_kind inferred macro_reason quote_reason side".split()
NUMBERS = "amount asset at back ceiling cycle fee i migration_at pool principal threshold".split()


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON key")
    return obj


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("pinned file changed " + path.name)
    return data


def read(path, digest):
    return json.loads(pinned(path, digest), parse_float=D, object_pairs_hook=unique)


def check():
    a = read(SOURCE / "Agreement.json", AGREE)
    v = read(SECOND / "Verification.json", VERIFY)
    assert a["agree"] is True and v["agreed"] is True and v["match"] is True
    assert v["all_common_fields_equal"] is True and v["mismatches"] == []
    for main, independent in (("projection","rows"), ("result","study"), ("second","result"),
                               ("attempt","attempt"), ("seal","seal")):
        assert a[main] == v[independent]
    # Compare hashes only for programs and saved result files. Never run the readers.
    for key, path in (("result", SOURCE/"Study.json"), ("second", SECOND/"Result.json"),
                      ("observer", SOURCE/"capture.py"), ("review", SOURCE/"reconcile.py")):
        pinned(path, a[key])
    attempt = read(SOURCE/"Attempt.json", a["attempt"])
    seal = read(SOURCE/"Seal.json", a["seal"])
    assert {k: seal[k] for k in v["frozen_code"]} == v["frozen_code"]
    assert attempt["program"] == seal["observer"] == a["observer"]
    assert attempt["plan"] == seal["plan"]
    for k, path in (("plan", SOURCE/"Plan.md"), ("reader", SECOND/"second.py"),
                    ("freeze", SECOND/"Freeze.md"), ("checks", SOURCE/"check_fiction.py"),
                    ("fixture", SECOND/"check.py")):
        pinned(path, seal[k])
    start, end = attempt["start"], attempt["end"]
    assert (start,end) == (1798592400,1798594200) and end+30 <= attempt["when"] < end+600
    reviews = read(SOURCE/"Rows.json", a["projection"])
    assert len(reviews) == v["all"]["rows"] == 151
    occurrences, assets, pools, numbered = set(), set(), {}, set()
    markets, sizes, cycles = Counter(), set(), Counter()
    times = []
    last_cycle = 0
    for i, row in enumerate(reviews):
        assert set(row) == set(FLAGS + TEXT + NUMBERS)
        assert all(type(row[k]) is bool for k in FLAGS)
        assert all(type(row[k]) is str and row[k].strip() for k in TEXT)
        assert all(row[k] is None or type(row[k]) in (int,D) for k in NUMBERS)
        assert all(type(row[k]) is int for k in ("i","asset","pool","cycle","principal","fee","threshold"))
        assert row["i"] == i and start <= row["at"] < end
        assert not times or times[-1] <= row["at"]
        times.append(row["at"])
        asset, pool, cycle = row["asset"], row["pool"], row["cycle"]
        assert cycle >= last_cycle and (asset, cycle) not in occurrences
        last_cycle = cycle
        occurrences.add((asset, cycle))
        for value in (asset, pool):
            assert value in numbered or value == len(numbered)+1
            numbered.add(value)
        assert asset != pool and asset not in pools and pool not in assets
        assert pools.setdefault(pool, asset) == asset
        assets.add(asset)
        markets[(asset, pool)] += 1
        sizes.add((asset, pool, row["principal"]))
        cycles[cycle] += 1
        assert all((row[k] is not None) == row["quote"] for k in ("amount", "back", "ceiling"))
        if row["quote"]:
            assert row["amount"] == row["principal"]
    assert len(markets) == len(assets) == len(pools) == v["all"]["markets"]
    assert len(cycles) == max(cycles)-min(cycles)+1
    gaps = dict(start_gap_s=times[0]-start, end_gap_s=end-times[-1],
                max_gap_s=max(t-s for s,t in zip(times,times[1:])))
    assert all(v["coverage"][k] == val for k, val in gaps.items())
    assert gaps["start_gap_s"] <= 90 and gaps["end_gap_s"] <= 90 and gaps["max_gap_s"] <= 120
    def counts(values):
        return {str(x): n for x,n in sorted(Counter(values).items())}
    return {"agreement_sha256": AGREE, "verification_sha256": VERIFY,
            "projection_sha256": a["projection"], "source": "progress50/steps/amounts/Rows.json",
            "window_utc": "[2026-12-30 01:00, 2026-12-30 01:30)",
            "boundary_seconds": {k: str(val.normalize()) for k,val in gaps.items()},
            "observations": len(reviews), "distinct_asset_cycle": len(occurrences),
            "cycles": len(cycles), "rows_per_cycle": counts(cycles.values()),
            "distinct_times": len(set(times)), "asset_aliases": len(assets), "pool_aliases": len(pools),
            "markets": len(markets), "market_size_groups": len(sizes),
            "markets_revisited": sum(n > 1 for n in markets.values()),
            "subsequent_market_reviews": sum(n-1 for n in markets.values()),
            "principal_raw": counts(r["principal"] for r in reviews),
            "fee_per_leg_micro": counts(r["fee"] for r in reviews),
            "populated_quote_amount": counts(r["amount"] for r in reviews if r["quote"]),
            "nonnull": {k:sum(r[k] is not None for r in reviews) for k in sorted(FLAGS+TEXT+NUMBERS)},
            "operator_attestations_only": v["operator_attestations_only"]}


if __name__ == "__main__":
    c = check()
    if c != json.loads((HERE/"Coverage.json").read_bytes()):
        raise SystemExit("Closed evidence changed")
    print("PASS", c["observations"], "reviews,", c["markets"], "market aliases,",
          c["subsequent_market_reviews"], "later visits")
