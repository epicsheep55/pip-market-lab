"""Read-only source, before/after and independent checks for PIP-381."""
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
STRICT = HERE.parents[1] / "steps/screen/strict"
STATIC = ("cash_cap", "fee_room", "lot_floor", "quote_guard", "repeat_asset", "setup_cost")
INTEGRATED = ("exact_units", "stop_gap", "critic")


def load(name):
    p = HERE / name
    assert p.resolve() == p
    return runpy.run_path(str(p))


def make_examples(checks):
    """Synthetic samples of the public, reference-only, pre-projection format."""
    models = (STRICT / "core/models.py").read_bytes()
    assert sha256(models).hexdigest() == "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a"
    roster, = [ast.literal_eval(n.value) for n in ast.parse(models).body
               if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "ROLE_NAMES"]
    assert len(roster) == 12
    reason = "Impact 1.000001% exceeds the 1% cap"
    statuses = checks["setup_cost"]
    raw = dict(source="live", mint="asset", pair="pool", quote_pool="pool", quote_mint_in_scope="asset",
               quote_full=True, quote_status="verified", quote_at=990, exit_quote_at=998,
               entry_quote_raw=500000, tokens_quote_raw=100, return_quote_raw=515000,
               quote_usdc_price=None, impact_pct=1.000001)

    def row(message=reason, *, at=1000, status="Two-way quote checked", complete=True,
            check=statuses["impact_over_cap"], **changes):
        votes = [dict(agent=k, vote="YES" if k == "RUG_GUARD" else "NO",
                      confidence=100, reason=message if k == "MACRO_CHIEF" else "Synthetic role")
                 for k in roster]
        e = raw | changes
        return dict(mode="live", event="skip", source="live", reference_only=True,
                    at=at, entered=False, approved=False, mint=e["mint"], amount=.50, yes=1,
                    plan=dict(amount=.50, gas_usd=.02), votes=votes, vetoes=["MACRO_CHIEF"],
                    quote_status=status, quote_check=check, quote_coverage=complete, evidence=e)

    yield "complete", row(), 1000, "Sale side inferred"
    yield "stale_display", row(), 1051, "Stale at display"
    yield "stale_review", row("Entry quote expired or missing", at=1051, complete=False,
                              status="Entry quote expired or missing", check="Jupiter USD 0.25"), 1051, "Stale at review"
    yield "cost", row(statuses["separate_cost_reason"], impact_pct=1.0, return_quote_raw=514999,
                      check=statuses["cost_detail"]), 1000, "possible cost over 5% before rent"
    fee = row("Unknown network fee", impact_pct=1.0, check=statuses["impact_at_cap"])
    fee["plan"]["gas_usd"] = None
    yield "unknown_fee", fee, 1000, "Network fee unknown"
    for i, example in enumerate(checks["lot_floor"]["examples"][:4]):
        status = example["status"]
        failure = row(status, complete=False, status=status, check=statuses["skipped_quote_field"],
                      quote_full=False, quote_status=status, quote_at=None, exit_quote_at=None,
                      quote_pool="", quote_mint_in_scope="", entry_quote_raw=None,
                      tokens_quote_raw=None, return_quote_raw=None, impact_pct=None)
        yield ("buy", "malformed_exit", "mixed", "unsupported")[i], failure, 1000, (
            "sale quote skipped", "Sale stage reported", "Route issue and impact above 1%", "Unsupported venue")[i]
    unknown = deepcopy(failure)
    unknown["evidence"]["quote_status"] = unknown["quote_status"] = unknown["votes"][-1]["reason"] = "<unexpected>"
    yield "unknown", unknown, 1000, "Quote issue unclear"
    both = row()
    both["vetoes"].insert(0, "RUG_GUARD")
    both["yes"] = 0
    next(v for v in both["votes"] if v["agent"] == "RUG_GUARD")["vote"] = "NO"
    yield "dual_veto", both, 1000, "Rug Filter veto recorded"


def integration(checks, explain, line):
    examples = {}
    no_direction = {"cost", "unknown_fee", "unknown", "stale_review", "unsupported"}
    for name, row, now, phrase in make_examples(checks):
        prior = deepcopy(row)
        shown = explain(row, viewed_at=now)
        text = line(row, viewed_at=now)
        assert row == prior and phrase in text and "<unexpected>" not in text
        assert name not in no_direction or shown["side"] == "unknown"
        if name == "mixed":
            assert shown["side"] == "buy_observed" and shown["risk"] == "impact"
            assert "sale quote skipped" not in text
        if name == "stale_display":
            assert shown["side"] == "sale_inferred" and shown["review_age"] == "within_60s"
        if name == "complete":
            assert shown["highest_pct"] == "1.000001" and shown["return_usdc"] == "0.515000"
            assert shown["side"] == "sale_inferred"
        if name == "cost":
            assert shown["return_usdc"] == "0.514999" and shown["risk"] == "cost"
        if name == "dual_veto":
            assert "Impact veto" in text and "Rug Filter veto recorded" in text
        # Never rehydrate a reduced review, or pull a missing pool from another visit.
        reduced = {k:v for k,v in row.items() if k not in ("evidence", "plan")}
        assert explain(reduced, viewed_at=now) == {} and line(reduced, viewed_at=now) == ""
        assert all(type(t) is str for t in shown.values())
        assert json.loads(json.dumps(shown), parse_int=float, parse_float=float) == shown
        examples[name] = dict(before=dict(coverage=row["quote_coverage"], status=row["quote_status"], vetoes=row["vetoes"],
                                           quote_check=row["quote_check"], macro=row["votes"][-1]["reason"]),
                              after=shown, optional_line=text)
    assert len(examples) == 11
    row = next(make_examples(checks))[1]
    old = load("Initial.py")["explain"]
    assert old(row, viewed_at=999)["side"] == "sale_inferred"
    for t in (999, None, "1000", True, float("nan")):
        assert explain(row, viewed_at=t)["side"] == "unknown"
    for plan in (None, {}, {"amount": True}, {"amount": .51}):
        assert explain(dict(row, plan=plan), viewed_at=1000)["side"] == "unknown"
    return dict(before_after=examples, redacted_rows_suppressed=len(examples),
                retained_counterexample="A view before the review formerly inferred a sale side.",
                bad_display_times_withheld=5, plan_conflicts_withheld=4)


def run():
    assert sys.version_info[:2] == (3,12) and __debug__
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    code = load("display.py")
    checks = {owner:load(owner+"/audit.py")["check"]() for owner in STATIC}
    for owner in INTEGRATED:
        checks[owner] = load(owner+"/audit.py")["check"](code["explain"])
    assert [checks[k][f] for k,f in (("exact_units","checks"), ("stop_gap","cases"), ("critic","checks"))] == [33,33,70]
    checks["execution"] = integration(checks, code["explain"], code["line"])
    names = ["display.py", "Initial.py", "recheck.py"] + [k+"/audit.py" for k in STATIC+INTEGRATED]
    return dict(contributors=len(checks), checks=checks, synthetic_only=True, actual_reviews_read=0,
                verified_trades=0, live_authority=False, app_changes=0,
                code_sha256={k:sha256((HERE/k).read_bytes()).hexdigest() for k in names})


if __name__ == "__main__":
    result = run()
    encoded = (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    assert encoded == (HERE / "Results.json").read_bytes()
    print("PIP-381 passed. Ten contributors, 33 precision checks, 33 age checks, 70 challenges.")
    for name, case in result["checks"]["execution"]["before_after"].items():
        print(name, case["optional_line"])
