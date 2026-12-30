"""Read the synthetic bytes independently. No import of the queue or its helpers."""

from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json

PIN = (
    "4f818d18ba4d9f91becdbad4d66ce46d8b0b6af6882bc4fec6e6fcbeffa435d8",
    "d16536dc104a5199a39d5cd1db870557c3ddd12b97434c10bc64ecef50c4006e",
)


def comparable(market, records, cutoff):
    """Only the cases in the pinned fixture are covered by this reference."""
    if len(records) != 1 or market["quote"] != "USDC":
        return False
    p = records[0]
    if any(p[k] != market[k] for k in ("mint", "pool", "quote")):
        return False
    if not (p["verified_identity"] and p["all_costs"]):
        return False
    stamps = [market["observation_ms"], market["received_ms"], p["buy_ms"],
              p["buy_received_ms"], p["sell_ms"], p["sell_received_ms"], cutoff]
    if None in stamps or sorted(stamps) != stamps:
        return False
    if cutoff - stamps[0] > 60_000 or cutoff - stamps[2] > 15_000:
        return False
    return (
        p["minimum_micro"] <= p["ticket_micro"] == 620_000 <= p["buy_depth_micro"]
        and 0 < p["bought_units"] == p["sell_units"] <= p["sell_depth_units"]
        and p["buy_cost_micro"] + p["locked_micro"] <= 180_000
        and p["sale_micro"] >= 613_800 + p["buy_cost_micro"] + p["sell_cost_micro"]
    )


def ordered(rows, quote_limit):
    # Exhaustive rankings. The tested queue uses bounded candidate lists instead.
    ranks = {
        "liquidity": sorted(rows, key=lambda x: (-x["tvl"], -x["volume_24h"], x["pool"])),
        "activity": sorted(rows, key=lambda x: (-x["volume_24h"], -x["tvl"], x["pool"])),
        "turnover": sorted(rows, key=lambda x: (-Fraction(x["volume_24h"], x["tvl"]),
                                                -x["volume_24h"], -x["tvl"], x["pool"])),
    }
    selected, used, quotes = [], set(), Counter()
    for lane in list(ranks) * 2:
        for row in ranks[lane]:
            if row["mint"] in used or quotes[row["quote"]] >= quote_limit:
                continue
            selected.append([lane, row["mint"], row["pool"], row["quote"]])
            used.add(row["mint"])
            quotes[row["quote"]] += 1
            break
    assert len(selected) == len(used) == 6
    return selected


def expected(catalog_bytes, proof_bytes):
    assert tuple(hashlib.sha256(b).hexdigest() for b in (catalog_bytes, proof_bytes)) == PIN
    snap, book = json.loads(catalog_bytes), json.loads(proof_bytes)
    assert snap["mode"] == "synthetic" and book["snapshot_sha256"] == PIN[0]
    assert len(snap["rows"]) == len(book["proofs"]) == 20_000
    pools = Counter(r["pool"] for r in snap["rows"])
    records, assets = defaultdict(list), defaultdict(list)
    for proof in book["proofs"]:
        records[proof["pool"]].append(proof)
    assert set(records) <= set(pools)
    assert Counter(map(len, records.values())) == {1: 17_600, 2: 1_200}
    for row in snap["rows"]:
        if pools[row["pool"]] > 1:
            continue
        row["tvl"], row["volume_24h"] = int(row["tvl"]), int(row["volume_24h"])
        assert row["tvl"] >= 10_000 and row["volume_24h"] >= 1_000
        row["good"] = comparable(row, records[row["pool"]], snap["decision_ms"])
        assert row["good"] == (int(row["pool"][1:]) % 50 in {*range(9), 49})
        assets[row["mint"]].append(row)
    chosen = []
    for group in assets.values():
        assert len({r["symbol"] for r in group}) == 1
        chosen.append(min(group, key=lambda r: (not r["good"], -r["tvl"], -r["volume_24h"], r["pool"])))
    ready = [r for r in chosen if r["good"]]
    needed = [r for r in chosen if not r["good"]]
    assert len(ready) == 4_000 and len(needed) == 14_800
    return {"comparisons": ordered(ready, 6), "queue": ordered(needed, 4)}
