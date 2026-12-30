"""PIP-437. Static field coverage in three closed studies. Never load their code."""
import ast
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "progress50/execution"
PINS = {
    55: ("disposition.py", "52ec72667f6b5dc4d5933eafe050e73840a0c2f279bbc04292fcc126857281a1",
         "a004bb9bdcad492dc97d56153d05806622e1cc485a81a8c96bdd58dd5ff088c0"),
    57: ("adapter.py", "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83",
         "75d6a21338d002d22a855e9f832d5b6929b59c2883a9b7214d11c2984c0568dd"),
    61: ("linked.py", "1647ca4bfa9eccde7bbd76ed4edbc40530eb8808c73ae1444289817b5affe2d3",
         "011a70ad8c7a11a07ddf460ea2999a8e557dce2e7dc4188329d7537d19216df4"),
}


def read(n):
    filename, source_hash, result_hash = PINS[n]
    folder = BASE / f"round{n}"
    source = (folder / filename).read_bytes()
    results = (folder / "Results.json").read_bytes()
    assert hashlib.sha256(source).hexdigest() == source_hash
    assert hashlib.sha256(results).hexdigest() == result_hash
    tree, summary = ast.parse(source), json.loads(results)
    assert summary["live_authority"] is False and summary["verified_trades"] == summary["official_credit"] == 0
    return tree, summary


def assigned(tree, name):
    [value] = [s.value for s in tree.body if isinstance(s, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == name for t in s.targets)]
    return value


def function(tree, name):
    [node] = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    return node


def keys(call):
    return {kw.arg for kw in call.keywords}


def check():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    (gate, g), (adapter, a), (link, l) = map(read, (55, 57, 61))
    assert [r["task"] for r in (g, a, l)] == ["PIP-408", "PIP-415", "PIP-429"]
    assert g["current_exact_pairs"] == g["archived_compatible_lots"] == 0
    identity = ast.literal_eval(assigned(gate, "LINK"))
    assert identity == {"observation", "asset", "pool"}
    root = identity | ast.literal_eval(assigned(gate, "FLAGS")) | ast.literal_eval(assigned(gate, "ROOT").right)
    leg = identity | ast.literal_eval(assigned(gate, "LEG").right)
    reader = function(gate, "examine")
    shared = assigned(reader, "binding").generators[0].iter.elts
    assert ast.unparse(shared[0]) == "*sorted(LINK)"
    common = identity | {ast.literal_eval(item) for item in shared[1:]}
    [update] = [s.value for s in reader.body if isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Call) and ast.unparse(s.value.func) == "binding.update"]
    assert {kw.arg: ast.unparse(kw.value) for kw in update.keywords} == {
        "buy_ms": "p['buy']['requested_ms']", "sale_ms": "p['sale']['requested_ms']",
        "token_units": "out['minimum_lot_raw']", "micro_usdc": "out['minimum_back_micro_usdc']"}
    receipt = common | keys(update)
    assert len(receipt) == a["required_confirmation_fields"] == 9
    assert "type(receipt[k]) is not type(v)" in ast.unparse(reader)
    assert "expiry is None" in ast.unparse(function(gate, "_leg"))
    assert "buy[1] != sale[0]" in ast.unparse(function(gate, "classify"))
    assert g["invented"]["lead"]["independent_receipt"]["changed_or_missing_held"] == 20

    row = function(adapter, "_row")
    sparse = keys(assigned(row.body[-1], "sparse"))
    projected = keys(assigned(function(adapter, "_selected"), "leg"))
    assert sparse <= root and projected <= leg
    assert leg - projected == identity | {"status", "requested_ms", "received_ms", "expires_ms"}
    assert root - sparse == identity | {"market_ok", "migration", "rug", "macro", "veto",
                                        "migration_ms", "market_ms", "review_ms"}
    closed = a["closed_synthetic_batches"]
    assert closed["compatible_bodies"] == closed["checker_unavailable"] == closed["provisional"] == 13
    assert closed["admissible"] == 0 and a["second_receipts_issued"] == 0
    assert closed["same_gaps_per_pair"] == dict.fromkeys(ast.literal_eval(assigned(adapter, "GAPS")), 13)

    facts = ast.literal_eval(assigned(link, "FACTS"))
    assert len(set(facts)) == l["summary_attributes"] == l["changed_summary_holds"] == 11
    assert "ADAPTER['adapt'](t, BASE)" in ast.unparse(function(link, "bound"))
    projection = ast.unparse(function(link, "project"))
    assert all(x in projection for x in ("t['candidates'][0]", "(0, 1)", "t['events'][:2]", "990 +"))
    records = l["compared"]
    assert records["unchanged"]["clean_binding"] is True
    for case in ("sale_echo_plus_one", "sale_request_and_echo_minus_one"):
        failed = records[case]
        assert failed["copied_summary_macro"] == "YES" and failed["native_macro"] == "NO"
        assert failed["clean_binding"] is False and failed["strict_pair"] is False
    assert records["sale_request_and_echo_minus_one"]["leg_checks_alone"] is True
    return {
        "pinned_files": 6,
        "PIP-408": {
            "receipt": sorted(receipt),
            "outside_receipt_root": sorted(root - common - {"buy", "sale"}),
            "outside_receipt_leg": sorted(leg - identity - {"input_raw", "minimum_raw", "requested_ms"}),
            "limit": "Inputs equal principal or buy minimum by separate checks. Null expiry is permitted. Receipt equality cannot establish origin.",
        },
        "PIP-415": {
            "sparse_root": sorted(sparse), "sparse_leg": sorted(projected),
            "missing": sorted(closed["same_gaps_per_pair"]),
            "limit": "13 provisional, zero admitted. HTTP codes, reported bps and elapsed time remain diagnostics.",
        },
        "PIP-429": {
            "typed_summary": list(facts), "also_checked": ["mint", "pair", "plan.amount"],
            "limit": "One preselected clean fixture, first candidate, events 0 and 1, synthetic clock. This cannot validate a different observation.",
        },
        "disproof": "Both one-unit mismatches changed native Macro to NO while a copied summary yielded YES. Matched request and echo passed separate leg checks despite a wrong buy minimum linkage.",
        "new_pair": "Bind independently retained source evidence to the observation, selected attempts and both exact responses. Recompute route, status, size, lot, minima, impacts and absolute timing including expiry. Recheck market and risk separately. Preserve any veto.",
        "verified_trades": 0,
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
