"""Chronology only. A repeated pair never supplies another row's missing evidence."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path


PIN = "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"


def check(rows):
    assert len(rows) == 179 and [r["i"] for r in rows] == list(range(179))
    assert all(a["at"] <= b["at"] and a["cycle"] <= b["cycle"]
               for a, b in zip(rows, rows[1:]))
    groups = defaultdict(list)
    for row in rows:
        assert type(row["asset"]) is int and type(row["pool"]) is int
        groups[row["asset"], row["pool"]].append(row)
    assert len(groups) == 43
    counts = Counter()
    traces = []
    for pair, history in groups.items():
        verified = [r for r in history if r["quote_reason"] == "verified"]
        if not verified:
            continue
        assert all(a["at"] < b["at"] and a["cycle"] < b["cycle"]
                   for a, b in zip(history, history[1:]))
        counts["pairs"] += 1
        counts["pairs_with_other_quote_labels"] += int(len(verified) < len(history))
        counts["pairs_with_multiple_macro_reasons"] += int(len({r["macro_reason"] for r in history}) > 1)
        for r in verified:
            assert r["inferred"] == r["macro_reason"]
            counts["verified_labels"] += 1
            if r["quote"] is False:
                assert r["amount"] is r["back"] is None and r["macro_reason"] == "route_impact"
                counts["missing_quote"] += 1
            else:
                assert r["quote"] is True and r["macro_reason"] == "cost"
                assert (r["i"], r["amount"], r["principal"], r["back"]) == (132, 500000, 500000, 482295)
                counts["recorded_quote"] += 1
            for scope, others in (
                ("earlier", [x for x in history if x["at"] < r["at"]]),
                ("later", [x for x in history if x["at"] > r["at"]]),
                ("elsewhere", [x for x in history if x["i"] != r["i"]]),
            ):
                counts[scope + "_observation"] += int(bool(others))
                counts[scope + "_different_quote_label"] += int(any(x["quote_reason"] != "verified" for x in others))
                counts[scope + "_different_macro_reason"] += int(any(x["macro_reason"] != r["macro_reason"] for x in others))
                counts[scope + "_same_size_different_macro_reason"] += int(any(
                    x["principal"] == r["principal"] and x["macro_reason"] != r["macro_reason"] for x in others))
                if r["quote"] is False:
                    counts[scope + "_quote_for_missing"] += int(any(x["quote"] for x in others))
                    counts[scope + "_same_size_quote_for_missing"] += int(any(
                        x["quote"] and x["principal"] == r["principal"] for x in others))
        # The full local history appears once per pair. Each item is a new
        # observation, never a repair of the preceding or following item.
        traces.append({"asset": pair[0], "pool": pair[1],
                       "verified_indices": [r["i"] for r in verified],
                       "timeline": [{k: r[k] for k in ("i", "at", "cycle", "principal", "quote_reason",
                                                       "macro_reason", "quote", "amount", "back")}
                                    for r in history]})
    assert (counts["verified_labels"], counts["missing_quote"], counts["recorded_quote"]) == (17, 16, 1)
    assert (counts["pairs"], counts["pairs_with_other_quote_labels"],
            counts["pairs_with_multiple_macro_reasons"]) == (6, 3, 2)
    assert counts["elsewhere_different_quote_label"] == 12
    assert counts["elsewhere_different_macro_reason"] == 9
    assert counts["earlier_quote_for_missing"] == 1 and counts["later_quote_for_missing"] == 0
    assert counts["elsewhere_same_size_quote_for_missing"] == 0
    assert sorted(i for t in traces for i in t["verified_indices"]) == [
        3, 39, 49, 57, 68, 70, 71, 72, 75, 81, 102, 105, 132, 141, 152, 162, 167]
    return {"window_sha256": PIN, "counts": dict(counts), "traces": traces,
            "conclusion": "Other visits cannot establish why this label was used or supply a missing quote."}


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[3] / "steps/window/Rows.json"
    content = path.read_bytes()
    assert sha256(content).hexdigest() == PIN
    facts = check(json.loads(content))
    assert json.loads(json.dumps(facts, allow_nan=False)) == facts
    print(json.dumps(facts["counts"], sort_keys=True))
