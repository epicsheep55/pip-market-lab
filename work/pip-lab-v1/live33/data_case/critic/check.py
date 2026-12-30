"""Synthetic-only candidate binding challenges. No decision or runtime inputs."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
BASE = HERE.parent


def check():
    trial = runpy.run_path(str(HERE / "source_control.py"))["check"]()
    fx = runpy.run_path(str(BASE / "fixtures.py"))
    summarize = runpy.run_path(str(BASE / "validator.py"))["summarize"]
    a, target = fx["example"]("A")
    b, other = fx["example"]("B")
    now = a["at"]
    if not (a["cycle"] == b["cycle"] and a["symbol"] == b["symbol"]
            and a["mint"] != b["mint"] and a["evidence"]["pair"] != b["evidence"]["pair"]):
        raise ValueError("insufficiently distinct fixtures")
    rejected, controls, failures = Counter(), Counter(), []

    def change(row, path, value):
        item = deepcopy(row)
        focus = item
        *parts, key = path.split(".")
        for part in parts:
            focus = focus[part]
        focus[key] = deepcopy(value)
        item["evidence_hash"] = fx["digest"](item["evidence"])
        return item

    def test(group, name, rows, expected=0, anchor=None, asof=now):
        request = deepcopy(target if anchor is None else anchor)
        lines = [x if isinstance(x, str) else json.dumps(x, allow_nan=False) for x in rows]
        immutable = deepcopy((lines, request))
        result = summarize(lines, request, asof)
        linked = result["linked"]
        if type(linked) is not int or linked != expected or (lines, request) != immutable:
            failures.append(name)
        (controls if expected else rejected)[group] += 1

    def semantic(group, name, row):
        # Recompute both commitments to force the semantic checks themselves.
        test(group, name, [row], anchor=fx["anchor"](row))

    test("valid", "single", [a], 1)
    test("valid", "neighbor_first", [b, a], 1)
    test("valid", "neighbor_last", [a, b], 1)
    test("valid", "neighbor_selected", [a, b], 1, other)
    test("identity", "absent", [])
    test("identity", "same_symbol_other_candidate", [b])
    test("identity", "duplicate_target", [a, a])
    test("identity", "duplicate_with_neighbor", [b, a, deepcopy(a)])
    test("identity", "conflicting_target", [a, change(a, "votes", b["votes"])])
    test("identity", "conflict_first", [change(a, "evidence", b["evidence"]), a])
    test("identity", "wrong_anchor", [a], anchor=other)
    for part in ("votes", "evidence", "mint"):
        test("substitution", "donor_" + part, [change(a, part, b[part])])
    merged = change(change(a, "votes", b["votes"]), "evidence", b["evidence"])
    test("substitution", "votes_and_evidence", [merged])
    for part in ("mint", "pair", "migration_pool", "migration_mint", "quote_pool",
                 "quote_mint_in_scope", "tokens_quote_raw", "return_quote_raw",
                 "quote_at", "exit_quote_at"):
        donor = change(a, "evidence." + part, b["evidence"][part])
        test("substitution", "donor_nested_" + part, [donor])
    altered = deepcopy(a)
    for key in ("tokens_quote_raw", "return_quote_raw", "quote_at", "exit_quote_at"):
        altered["evidence"][key] = b["evidence"][key]
    altered["evidence_hash"] = fx["digest"](altered["evidence"])
    test("substitution", "whole_neighbor_quote", [altered])
    # Two individually incomplete rows must not be assembled into one pair.
    left = change(a, "evidence.return_quote_raw", None)
    right = change(a, "evidence.entry_quote_raw", None)
    test("substitution", "split_legs", [left, right])
    test("substitution", "split_legs_reverse", [right, left])

    # Both the row and plan must equal the externally expected six-decimal amount.
    for path in ("amount", "plan.amount"):
        for i, value in enumerate((0.499999, 0.500001, 0.5000001, 0.5000000000000001,
                                   0.82, True, "0.500000")):
            semantic("amount", path + str(i), change(a, path, value))
    for i, raw in enumerate((499999, 500001, 820000, 500000.0, "500000", True)):
        semantic("amount", "micro" + str(i), change(a, "evidence.entry_quote_raw", raw))
    for raw in (499999, 500001, 820000):
        resized = change(change(a, "amount", raw / 1_000_000), "plan.amount", raw / 1_000_000)
        resized = change(resized, "evidence.entry_quote_raw", raw)
        semantic("amount", "resized" + str(raw), resized)

    reference = dict(synthetic=True, cycle=a["cycle"], at=now, provider="fictional",
                     requested=True, http_observed=True, quote_coverage=True,
                     price="reference", diagnostic="paired")
    test("scope", "provider_summary", [reference])
    test("scope", "provider_with_wrong_candidate", [b, reference])
    test("scope", "provider_copied_onto_wrong_candidate", [dict(b, **reference)])
    test("scope", "provider_claim_replaces_evidence", [change(a, "evidence", reference)])
    test("scope", "provider_claim_replaces_votes", [change(a, "votes", [reference])])
    test("scope", "unbound_metadata", [dict(a, **reference)])
    test("scope", "other_cycle", [change(a, "cycle", a["cycle"] - 1)])
    test("scope", "other_decision", [change(a, "at", now - 1)])
    for i, (name, value) in enumerate((
            ("reference_only", True), ("reference_only", 0), ("quote_coverage", False),
            ("approved", False), ("event", "preview"), ("source", "reference"),
            ("evidence.source", "mock"), ("evidence.quote_status", "unconfirmed"),
            ("evidence.contract_safe", False), ("evidence.quote_full", 1),
            ("evidence.return_quote_raw", 0), ("evidence.tokens_quote_raw", True),
            ("evidence.quote_pool", b["evidence"]["pair"]),
            ("evidence.quote_mint_in_scope", b["mint"]),
            ("evidence.migration_pool", b["evidence"]["pair"]))):
        semantic("scope", "internal_" + str(i), change(a, name, value))
    for i, (name, value) in enumerate((("yes", 11), ("yes", 10.0), ("vetoes", ["RUG_GUARD"]),
                                      ("faults", ["fictional"]), ("approved", 1),
                                      ("votes", a["votes"][:-1]),
                                      ("votes", a["votes"][:-1] + [a["votes"][0]]))):
        semantic("ballot", "ballot_" + str(i), change(a, name, value))
    for role in ("RUG_GUARD", "MIGRATION", "MACRO_CHIEF"):
        votes = deepcopy(a["votes"])
        for v in votes:
            if v["agent"] == role:
                v["vote"] = "NO"
            if v["agent"] == "TG_SCANNER":
                v["vote"] = "YES"
        semantic("ballot", "masked_" + role, change(a, "votes", votes))
    test("clock", "prior_check_held_too_long", [a], asof=now + 61)
    test("clock", "future_decision", [a], asof=now - 1)
    for i, (part, stamp) in enumerate((
            ("quote_at", now - 61), ("quote_at", now - 16), ("exit_quote_at", now - 7),
            ("exit_quote_at", now + 1), ("quote_at", True), ("exit_quote_at", "invalid"))):
        semantic("clock", "stamp_" + str(i), change(a, "evidence." + part, stamp))
    stale = change(change(a, "evidence.quote_at", now - 61), "evidence.exit_quote_at", now - 60)
    semantic("clock", "old_pair", stale)
    edge = change(a, "evidence.quote_at", now - 15)
    test("valid", "exact_twelve", [edge], 1, fx["anchor"](edge))
    semantic("clock", "beyond_twelve", change(edge, "evidence.quote_at", now - 15.001))
    test("valid", "exact_sixty", [a], 1, asof=now + 54)
    test("clock", "beyond_sixty", [a], asof=now + 54.001)

    for part in ("cycle", "at", "quote_at", "exit_quote_at", "amount_raw"):
        test("anchor", "anchor_" + part, [a], anchor=target | {part: target[part] + 1})
    for part in ("mint", "pair", "decision_sha256"):
        test("anchor", "anchor_" + part, [a], anchor=target | {part: other[part]})
    test("anchor", "other_quote_asset", [a], anchor=target | {"asset": "other"})
    test("schema", "duplicate_cycle", ['{"cycle":0,' + json.dumps(a)[1:]])
    test("schema", "duplicate_amount", ['{"amount":0.82,' + json.dumps(a)[1:]])
    for val in ("0.500000000000000001", "0.499999999999999999"):
        test("amount", "beyond_float_" + val, [json.dumps(a).replace('"amount": 0.5', '"amount": ' + val)])
    # Candidate collision must be checked before excluding other rows.
    for field in ("mint", "pair", "quote_pool", "quote_mint_in_scope", "migration_pool", "migration_mint"):
        alias = change(b, "evidence." + field, a["evidence"][field])
        test("collision", "collision_" + field, [a, alias])
    if failures:
        raise AssertionError(("candidate binding disagreement", failures))
    return {"synthetic": True, "controls": sum(controls.values()),
            "rejected": sum(rejected.values()), "groups": dict(rejected),
            "source_control": trial, "actual_receipts": 0, "fresh_sales": 0,
            "authorization": False}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))

