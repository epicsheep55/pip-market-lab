"""Inspect only the staged public study exports. Print one aggregate JSON document."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from issuer_trial import MAX_AGE, assess


def review(records, allocations):
    distinct, raw = {}, 0
    for row in records:
        raw += 1
        key = row["cycle"], row["mint"], row["pair"], row["quote_mint"]
        if key in distinct and distinct[key] != row:
            raise ValueError("Conflicting review records")
        distinct[key] = row
    known = defaultdict(list)
    for value in allocations:
        known[value["mint"], value["pair"], value["quote"]].append(value)
    eligible, verdicts, late, expired = [], Counter(), Counter(), 0
    labels = Counter()
    for row in distinct.values():
        scope = row["mint"], row["pair"], row["quote_mint"]
        matched = known.get(scope, [])
        available = [v for v in matched if v["verified"] <= row["at"]]
        if not available:
            # Coverage diagnostics distinguish later receipts from missing
            # markets. The actual decision receives no proof in either case.
            late["postdated" if matched else "unmatched"] += 1
            value = None
        else:
            value = max(available, key=lambda v: v["verified"])
            quantities = {tuple(a[k] for k in ("issue", "curve", "direct", "other"))
                          for a in available}
            if len(quantities) != 1:
                raise ValueError("Conflicting same-market distribution records")
            gap = row["at"] - value["verified"]
            eligible.append(gap)
            expired += gap > MAX_AGE
            labels[row["label"]] += 1
        verdicts[assess(row, value).status] += 1
    return {
        "raw_reviews": raw,
        "duplicates_removed": raw - len(distinct),
        "unique_reviews": len(distinct),
        "unique_markets": len({key[1:] for key in distinct}),
        "no_matching_record": late["unmatched"],
        "first_receipt_after_review": late["postdated"],
        "aggregate_available_at_review": len(eligible),
        "available_by_label": dict(labels),
        "receipt_age_seconds": [round(min(eligible), 3), round(max(eligible), 3)] if eligible else [],
        "over_120s_old": expired,
        "issuer_classifications": dict(verdicts),
        "certified_passes": verdicts["PASS"],
        "note": "Archive distributions are descriptive. No candidate-bound proof or retention series.",
    }


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "pip-market-archive"
    records = read_json(folder / "baseline.json") + read_json(folder / "later.json")
    print(json.dumps(review(records, map(read_json, sorted(folder.glob("*-allocation.json")))),
                     indent=2, sort_keys=True))
