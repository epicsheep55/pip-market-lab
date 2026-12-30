"""Reproduce PIP-437, read-only, with the isolated Python 3.12 interpreter."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
NAMED = {"execution", "quote_guard", "cash_cap", "exact_units", "fee_room",
         "lot_floor", "repeat_asset", "setup_cost", "stop_gap", "critic"}


def fingerprint(name):
    path = HERE / name
    if path.resolve() != path or not path.is_relative_to(HERE):
        raise RuntimeError("unexpected dependency")
    return sha256(path.read_bytes()).hexdigest()


def evidence():
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
        raise RuntimeError("use Python 3.12 -B -I -S")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    assert len(owners) == len(NAMED) == len({row["file"] for row in owners})
    assert {row["id"] for row in owners} == NAMED
    for row in owners:
        assert set(row) == {"file", "id", "task"} and row["task"].strip()
        assert row["file"] == ("bind.py" if row["id"] == "execution" else row["id"] + "/audit.py")
    files = ["Contract.md", "Owners.json", "verify.py"] + [row["file"] for row in owners]
    return {file: fingerprint(file) for file in sorted(files)}


def comparison(b, inspect):
    """A genuinely separate nine-field claim compared with altered projections."""
    fixture, new = b["fixture"], b["NEW"]
    ref = fixture()
    review, receipt = ref["review"], ref["receipt"]
    old = b["nine"](receipt)
    assert len(old) == 9 and review["veto"] is True
    original = b["project"](review, receipt)
    assert new["examine"](original, old)["admissible"] is True
    checks = {"visible_but_unbound": [], "discarded": [], "prior_holds": [], "pin_only": []}
    for i, side in enumerate(("buy", "sale")):
        leg = receipt[side]
        for key, value, kind in (
            ("output_raw", str(int(leg["output_raw"])-1), "visible_but_unbound"),
            ("received_ms", leg["received_ms"]+1, "visible_but_unbound"),
            ("impact_pp", "-0.25", "visible_but_unbound"),
            ("expires_ms", review["review_ms"]+1, "visible_but_unbound"),
            ("attempt", leg["attempt"]+2, "discarded"),
            ("reported_bps", 73, "discarded"),
            ("impact_pp", "1.01", "prior_holds"),
            ("expires_ms", review["review_ms"], "prior_holds"),
            ("status", "unavailable", "prior_holds"),
        ):
            p = fixture()
            p["receipt"][side][key] = value
            projected = b["project"](review, p["receipt"])
            assert (projected == original) == (kind == "discarded")
            assert b["nine"](p["receipt"]) == old
            assert new["examine"](projected, old)["admissible"] is (kind != "prior_holds")
            assert inspect(p)["reasons"] == [side + "_" + key]
            checks[kind].append(side + "_" + key)
        # A coordinated edit survives semantic agreement and the old summary.
        # An immutable prior trace is needed to distinguish this from a new observation.
        p = fixture()
        p["trace"]["events"][i]["end_ms"] += 1
        p["receipt"][side]["received_ms"] += 1
        assert new["examine"](b["project"](review, p["receipt"]), old)["admissible"]
        assert inspect(p)["reasons"] == ["unbound_trace"]
        checks["pin_only"].append(side + "_aligned_response_shift")
    for key, value in (("cycle", 2), ("network", "other"), ("venue", "other"), ("quote", "other")):
        p = fixture()
        p["receipt"][key] = value
        assert b["project"](review, p["receipt"]) == original
        assert b["nine"](p["receipt"]) == old
        assert inspect(p)["reasons"] == ["receipt_scope"]
        checks["discarded"].append(key)
    assert list(map(len, checks.values())) == [8,8,6,2]
    return checks


def build(pins):
    b = runpy.run_path(str(HERE / "bind.py"))
    fixture = b["fixture"]
    seen, outcomes = {}, Counter()

    def inspect(p):
        # Deduplicate identical test inputs across different specialists and rechecks.
        # Nothing from the packets, including their fingerprints, is published.
        raw = json.dumps(p, sort_keys=True, separators=(",", ":"), allow_nan=False,
                         default=lambda v: {"_bytes": v.hex()}).encode("ascii")
        key = sha256(raw).digest()
        out = b["inspect"](p)
        assert type(out["matched"]) is bool and bool(out["reasons"]) != out["matched"]
        assert all(out[k] is False for k in ("trusted", "live_authority", "admissible"))
        assert all(type(out[k]) is int and out[k] == 0 for k in
                   ("verified_trades", "official_credit", "calls", "delay_ms"))
        assert seen.setdefault(key, out) == out
        outcomes["matched" if out["matched"] else "held"] += 1
        return out

    proofs = {}
    for name in sorted(NAMED - {"execution"}):
        check = runpy.run_path(str(HERE / name / "audit.py"))["check"]
        if name == "quote_guard":
            proofs[name] = check()
            continue
        before = outcomes.copy()
        result = proofs[name] = check(fixture, inspect)
        actual = outcomes - before
        # Critic checks determinism by replaying each of its cases exactly once.
        if name == "critic":
            assert actual.total() == 2 * result["checks"]
            assert all(k % 2 == 0 for k in actual.values())
            outcomes.subtract({k:v//2 for k,v in actual.items()})
    assert outcomes == {"held":680, "matched":43}
    specialists = dict(cases=outcomes.total(), **outcomes)
    comparison_checks = comparison(b, inspect)
    assert outcomes == {"held":704, "matched":43}
    unique_matches = sum(out["matched"] for out in seen.values())
    assert unique_matches == 9
    for n in (1,2,3):
        p = fixture(n)
        assert p["review"]["veto"] and not p["review"]["macro"]
        assert b["OLD"]["seal"](p["trace"]) == b["PINS"][n]
        assert b["inspect"](p)["matched"]
    return dict(task="PIP-437", contributors=len(NAMED), synthetic_only=True,
                specialist_cases=specialists, comparison=comparison_checks,
                all_case_expectations=dict(cases=outcomes.total(), **outcomes),
                distinct_packets=dict(total=len(seen), held=len(seen)-unique_matches, matched=unique_matches,
                                      original_controls=3, equivalent_decimal_variants=6),
                veto_retained=True, prior_pairs_promoted=0, trusted=False, admissible=False, calls=0,
                delay_ms=0, official_credit=0, verified_trades=0, live_authority=False,
                decision="Hold. Exact agreement has no independent witness.",
                proofs=proofs, source_sha256=pins)


def main():
    pins = evidence()
    saved = json.loads((HERE / "Result.json").read_bytes())
    assert saved["source_sha256"] == pins, "proof file changed"
    result = build(pins)
    assert json.dumps(saved, sort_keys=True) == json.dumps(result, sort_keys=True), "receipt changed"
    print(json.dumps({k: result[k] for k in ("task", "contributors", "all_case_expectations",
          "distinct_packets", "verified_trades", "decision")}))


if __name__ == "__main__":
    main()
