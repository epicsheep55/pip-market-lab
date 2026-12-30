"""Invented route alternatives. A valid-looking alternate still makes the step ambiguous."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


seed = run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))["seed"]


def _variants(step):
    info = step["swapInfo"]
    yield "null", {"candidateSwaps": None}, True
    yield "empty", {"candidateSwaps": []}, True
    for name, value in (
        ("wrong_bool", False), ("wrong_number", 0), ("wrong_text", "[]"),
        ("wrong_map", {}), ("null_item", [None]), ("empty_item", [{}]),
        ("same_swap", [deepcopy(info)]),
        ("other_swap", [dict(info, label="Unsupported")]),
        ("hidden_second", [deepcopy(info), dict(info, label="Unsupported")]),
        ("nested", [{"candidateSwaps": [deepcopy(info)]}]),
    ):
        yield name, {"candidateSwaps": value}, False


def cases():
    for layout, settings in (("direct", {"direct": True}), ("simple", {}), ("split", {"split": True})):
        prefix = "fallback_" + layout
        base = seed(prefix + "_omitted", "keep", "consistent",
                    "Audited path with no alternative swaps.", **settings)
        for side in ("buy", "sale"):
            for step in base[side]["routePlan"]:
                step.pop("candidateSwaps", None)
        yield deepcopy(base)
        for side in ("buy", "sale"):
            for index, step in enumerate(base[side]["routePlan"]):
                for variant, mutation, ok in _variants(step):
                    row = deepcopy(base)
                    row.update(id=f"{prefix}_{side}_{index}_{variant}",
                               expect="keep" if ok else "hold",
                               kind="consistent" if ok else "original_hold",
                               reason=("No alternate swap specified." if ok else
                                       "Original step rejects malformed or nonempty candidateSwaps."))
                    row[side]["routePlan"][index].update(mutation)
                    yield row


if __name__ == "__main__":
    import json
    from collections import Counter

    rows = list(cases())
    assert len(rows) == len({r["id"] for r in rows}) == 147
    signatures = set()
    for r in rows:
        b, s = r["buy"], r["sale"]
        assert b["otherAmountThreshold"] == s["inAmount"]
        assert r["prior_buy"] is r["prior_sale"] is None
        signatures.add(json.dumps([b, s], sort_keys=True, default=str))
        positions = [h["candidateSwaps"] for q in (b, s) for h in q["routePlan"] if "candidateSwaps" in h]
        assert len(positions) <= 1
        accepted = all(v is None or (type(v) is list and len(v) == 0) for v in positions)
        assert (r["expect"] == "keep") == (r["kind"] == "consistent") == accepted
    assert len(signatures) == len(rows)
    counts = Counter(r["kind"] for r in rows)
    assert counts == {"consistent": 27, "original_hold": 120}
    print("Unique synthetic pairs", len(rows), dict(counts))
