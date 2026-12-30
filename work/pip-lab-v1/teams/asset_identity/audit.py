"""PIP-243. One pinned directory extract. Standard-library only, no network or orders."""
from __future__ import annotations

import hashlib
import itertools
import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal as D
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "solana_catalog" / "Snapshot.json"
DIGEST = "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49"
WIDTHS = ("0", "0.01", "0.1", "1", "5", "10")
FIELDS = {"tvl": ("tvl",), "volume": ("volume_24h",), "both": ("tvl", "volume_24h")}

# Public mainnet references from Circle, Solana and Tether. See README.md.
# Address equality is documentary evidence about a reported field only.
MAINNET = "solana-mainnet"
REFERENCES = {
    (MAINNET, "SPL", "USDC"): "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
    (MAINNET, "SPL", "WSOL"): "So11111111111111111111111111111111111111112",
    (MAINNET, "SPL", "USDT"): "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
}


def require(ok, failure):
    if not ok:
        raise ValueError(failure)


def load_snapshot(source=SOURCE):
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "Different input release")
    data = json.loads(raw)
    validate(data)
    return data


def normalized(label):
    require(type(label) is str and label.isascii() and label.isprintable()
            and bool(label.strip()), "Unsupported display label")
    return label.strip().casefold()


def reference_check(network, program, claimed, mint):
    expected = REFERENCES.get((network, program, claimed))
    if expected is None or not mint:
        return "unresolved"
    return "matches_document" if expected == mint else "different_from_document"


def route_key(network, quote_program, row):
    """An exact route key for a same-pool comparison, not a proof of the project."""
    key = (network, row["token_program"], row["mint"], quote_program, row["quote_mint"], row["pool"])
    require(all(type(v) is str and v.isascii() and v.isprintable() and v and v.strip() == v
                for v in key), "Incomplete route key")
    require(row["mint"] != row["quote_mint"], "Same asset on both sides")
    return key


def compare_lot(entry, exit_row, max_age_ms):
    """Offline evidence check only. No route changes, filled-order claims or eligibility."""
    def verifiable(item):
        obs, decision = item.get("observation_ms"), item.get("decision_ms")
        return (type(obs) is int and type(decision) is int and 0 < obs <= decision
                and decision - obs <= max_age_ms and item.get("time_verified") is True)

    require(type(max_age_ms) is int and max_age_ms >= 0, "Invalid age limit")
    issues = []
    try:
        keys = [route_key(item["network"], item["quote_program"], item)
                for item in (entry, exit_row)]
        if keys[0] != keys[1]:
            issues.append("different_route")
    except (KeyError, ValueError):
        issues.append("incomplete_route")
    if not all(verifiable(item) for item in (entry, exit_row)):
        issues.append("missing_or_stale_time")
    elif entry["decision_ms"] >= exit_row["observation_ms"]:
        issues.append("nonchronological")
    units = [item.get("base_units") for item in (entry, exit_row)]
    if not all(type(x) is int and x > 0 for x in units) or units[0] != units[1]:
        issues.append("different_or_unknown_units")
    if entry.get("side") != "buy" or exit_row.get("side") != "sell":
        issues.append("wrong_direction")
    return {"same_route_time_and_quantity": not issues, "issues": issues,
            "after_cost_result": None, "eligible_to_trade": False}


def join_diagnostic(rows):
    # A self-join demonstrates mistaken matches. It is never a later observation.
    route = [route_key(MAINNET, "SPL", row) for row in rows]
    labels = [normalized(row["symbol"]) for row in rows]
    pairs = list(itertools.product(range(len(rows)), repeat=2))
    same_labels = [(i, j) for i, j in pairs if labels[i] == labels[j]]
    return {"self_join_only": True, "possible_ordered_pairs": len(pairs),
            "same_label": len(same_labels),
            "same_label_different_mint": sum(rows[i]["mint"] != rows[j]["mint"] for i, j in same_labels),
            "same_exact_route": sum(route[i] == route[j] for i, j in pairs),
            "matched_later_prices": 0}


def validate(data):
    require(data["experiment"] == "PIP-237" and data["status"] == "two_pages"
            and data["private"] is True and data["research_only"] is True
            and data["approved"] == 0 and data["eligible_to_trade"] is False,
            "Wrong source scope")
    require(data["row_time_verified"] is False and
            data["reported_time_unknown"] == data["unique_bases"], "Unexpected timing evidence")
    require(sum(data["excluded"].values()) + data["eligible_pools"] == data["rows"]
            and data["unique_bases"] + data["other_pools_for_same_base"] == data["eligible_pools"]
            and sum(data["quotes"].values()) == data["unique_bases"], "Inconsistent denominators")
    pages = data["pages"]
    require(len(pages) == 2 and sum(p["rows"] for p in pages) == data["rows"]
            and pages[0]["received_ms"] <= pages[1]["sent_ms"]
            and all(p["sent_ms"] <= p["received_ms"] <= data["assessed_ms"] <= data["complete_ms"]
                    and p["received_ms"] - p["sent_ms"] == p["transport_ms"] for p in pages),
            "Inconsistent chronology")
    rows = data["shortlist"]
    require(len(rows) == 20 and all(len({r[f] for r in rows}) == len(rows) for f in ("mint","pool")),
            "Repeated or missing base or pool")
    labels = Counter(normalized(r["symbol"]) for r in rows)
    for r in rows:
        require(r["mint"] and r["pool"] and r["mint"] != r["quote_mint"], "Invalid pair")
        require(r["observation_ms"] is None and type(r["ambiguous_symbol"]) is bool,
                "Unexpected shortlist evidence")
        require(labels[normalized(r["symbol"])] == 1 or r["ambiguous_symbol"],
                "A repeated label lacks the wider warning")
        for field in FIELDS["both"]:
            value = D(r[field])
            require(value.is_finite() and value > 0, "Missing or invalid reported number")
    require(rows == sorted(rows, key=lambda r: (-D(r["tvl"]), -D(r["volume_24h"]), r["pool"])),
            "Changed source ranking")


def largest(rows, fields, bps):
    """Enumerate candidate lower corners. Every optimum has observed coordinate minima."""
    require(bool(rows) and D(bps).is_finite() and D(bps) >= 0, "Invalid window")
    factor = D(1) + D(bps) / 10000
    vectors = [tuple(D(row[f]) for f in fields) for row in rows]
    require(all(x.is_finite() and x > 0 for vector in vectors for x in vector), "Invalid window metric")
    axes = [sorted(set(axis)) for axis in zip(*vectors)]
    best = []
    for lower in itertools.product(*axes):
        limits = tuple((v, v * factor) for v in lower)
        part = [r for r, vector in zip(rows, vectors)
                if all(lo <= x <= hi for (lo, hi), x in zip(limits, vector))]
        if len(part) > len(best):
            best = part
    return best


def sizes(rows, bps="1"):
    return {name: len(largest(rows, fields, bps)) for name, fields in FIELDS.items()}


def bounds(group, field):
    values = [D(r[field]) for r in group]
    lo, hi = min(values), max(values)
    return {"min": str(lo), "max": str(hi), "range": str(hi - lo),
            "width_bps": format((hi / lo - 1) * 10000, ".9f")}


def overlap(rows):
    """Condition on quote and marginal group sizes. All volume subset assignments weigh equally."""
    tv = {r["rank"] for r in largest(rows, FIELDS["tvl"], "1")}
    vol = {r["rank"] for r in largest(rows, FIELDS["volume"], "1")}
    n, a, b, k = len(rows), len(tv), len(vol), len(tv & vol)
    ways = {i: comb(a, i) * comb(n - a, b - i) for i in range(max(0, b+a-n), min(a, b)+1)}
    total = comb(n, b)
    require(sum(ways.values()) == total, "Inconsistent conditional distribution")
    return {"quote": rows[0]["quote"], "n": n, "tvl_group": a, "volume_group": b,
            "shared": k, "assignments": total, "by_overlap": {str(i): x for i, x in ways.items()},
            "lower_inclusive": sum(x for i, x in ways.items() if i <= k),
            "upper_inclusive": sum(x for i, x in ways.items() if i >= k),
            "two_sided": sum(x for x in ways.values() if x <= ways[k]),
            "assumption": "Exchangeable assignments within quote. Exploratory only."}


def review(row, repeated, groups):
    """The pinned screen documents the classic SPL quote program in its source contract."""
    key = normalized(row["symbol"])
    q = reference_check(MAINNET, "SPL", row["quote"], row["quote_mint"])
    # Test only a specific hypothetical mapping. A different wrapper may have its own mint.
    usdt_comparison = None
    if key in {"bep20-usdt", "usdt"}:
        usdt_comparison = reference_check(MAINNET, row["token_program"], "USDT", row["mint"])
    return {
        "rank": row["rank"], "shortlist_repeated_label": key in repeated,
        "wider_shared_label": row["ambiguous_symbol"],
        "in_largest_one_bp_groups": [k for k, ranks in groups.items() if row["rank"] in ranks],
        "cross_chain_example": {"monero": "XMR relation unknown", "trc20": "standard name only",
                                "bep20-usdt": "comparison to documented Solana USDT only"}.get(key),
        "quote_reference": q, "if_canonical_solana_usdt": usdt_comparison,
        "base_project_evidence": "missing", "pool_and_transfer_checks": "missing",
        "independent_observation_time": "missing", "same_units_round_trip": "missing",
        "full_costs": "missing", "realized_cash": None,
        "review_only": True, "eligible_to_trade": False,
    }


def analyze(data):
    validate(data)
    rows = [dict(r, rank=i) for i, r in enumerate(data["shortlist"], 1)]
    labels = Counter(normalized(r["symbol"]) for r in rows)
    literal = Counter(r["symbol"] for r in rows)
    repeated = {k for k, count in labels.items() if count > 1}
    quote_counts = Counter(r["quote"] for r in rows)
    main = quote_counts.most_common(1)[0][0]
    common = [r for r in rows if r["quote"] == main]
    first = {}
    for r in rows:
        first.setdefault(normalized(r["symbol"]), r)
    groups = {k: largest(rows, f, "1") for k, f in FIELDS.items()}
    ranks = {k: [r["rank"] for r in group] for k, group in groups.items()}
    evaluations = [review(row, repeated, ranks) for row in rows]
    omissions = [sizes(rows[:i] + rows[i+1:]) for i in range(len(rows))]
    variants = {"first_per_label": list(first.values()), "most_common_quote": common,
                "exclude_all_wider_shared": [r for r in rows if not r["ambiguous_symbol"]]}
    return {
        "study": "PIP-243", "post_hoc": True, "source_sha256": DIGEST,
        "source_complete_utc": datetime.fromtimestamp(data["complete_ms"]/1000, UTC).isoformat(timespec="milliseconds"),
        "source": {"pools": data["rows"], "screened_in": data["eligible_pools"],
                   "base_mints": data["unique_bases"], "wider_shared": data["mints_with_shared_symbol"],
                   "observation_time_unknown": data["reported_time_unknown"], "quotes": data["quotes"]},
        "shortlist": {"rows": len(rows), "mints": len({r["mint"] for r in rows}),
                      "pools": len({r["pool"] for r in rows}), "quotes": dict(quote_counts),
                      "distinct_labels": len(literal), "normalized_distinct": len(labels),
                      "repeated_exact": {k: n for k, n in literal.items() if n > 1},
                      "rows_with_repeated_labels": sum(labels[k] for k in repeated),
                      "extra_slots": len(rows) - len(labels),
                      "same_label_pairs": sum(comb(n, 2) for n in labels.values()),
                      "wider_shared": sum(r["ambiguous_symbol"] for r in rows),
                      "documented_quote_matches": sum(r["quote_reference"] == "matches_document" for r in evaluations),
                      "project_mappings_proven": 0, "observations_timed": 0,
                      "same_quantity_sales_priced": 0, "eligible_to_trade": 0, "after_cost_result": None},
        "numeric_column_checksums_only": {f: str(sum(D(r[f]) for r in rows)) for f in FIELDS["both"]},
        "join_diagnostic": join_diagnostic(rows),
        "max_size_by_bps": {bps: sizes(rows, bps) for bps in WIDTHS},
        "one_bp": {"ranks": ranks, "ranges": {k: {f: bounds(g, f) for f in FIELDS["both"]} for k, g in groups.items()},
                   "drop_each_range": {k: [min(item[k] for item in omissions), max(item[k] for item in omissions)]
                                       for k in FIELDS},
                   "variants": {name: {"n": len(subset), **sizes(subset)} for name, subset in variants.items()},
                   "conditional_overlap": overlap(common)},
        "review": evaluations,
    }


if __name__ == "__main__":
    report = analyze(load_snapshot())
    (HERE / "Audit.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                    encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in report.items() if k != "review"}, indent=2))
