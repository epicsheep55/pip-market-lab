"""PIP-375. Read-only verification, no source program imports or data requests."""
import ast
from collections import Counter
from contextlib import redirect_stdout
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
STEPS = HERE.parents[1] / "steps"
OWNERS = "cash_cap exact_units fee_room lot_floor quote_guard repeat_asset setup_cost stop_gap critic".split()
ROWS = "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"
ORIGINAL = "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
MATCH = "128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94"


def pinned(name, digest):
    path = STEPS / name
    assert path.resolve() == path
    payload = path.read_bytes()
    assert sha256(payload).hexdigest() == digest, name
    return payload


def defs(source, names, values):
    """Compile only named pure helper definitions from sealed sources."""
    functions = [f for f in ast.parse(source).body
                 if isinstance(f, ast.FunctionDef) and f.name in names]
    assert {f.name for f in functions} == set(names)
    assert not any(f.decorator_list for f in functions)
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<pure tests>", "exec"), values)
    return values


def impact_proof(classify):
    attempt = json.loads(pinned("window/Attempt.json",
                                "9609f6ae2fc2baf140bbdf1b68aa4f4c6846e11fadd9c4f67c075adb0ab5f155"))
    assert attempt["underlying"][-1] == ORIGINAL
    old = ast.parse(pinned("screen/before/data/entry_quotes.py", ORIGINAL))
    fn, = [n for n in old.body if getattr(n, "name", "") == "enrich_quotes"]
    nodes = {n.lineno: n for n in ast.walk(fn) if isinstance(n, ast.stmt)}
    assert "tokens, impact = await _leg" in ast.unparse(nodes[406])
    assert ast.unparse(nodes[411].test) == "impact > MAX_SLIPPAGE_PCT"
    assert isinstance(nodes[411].body[0], ast.Return)
    assert "on entry · exit quote skipped" in ast.unparse(nodes[411])
    assert "reverse_impact = await _leg" in ast.unparse(nodes[415])
    saved = {n.arg: n.value for n in nodes[424].value.keywords}
    assert ast.unparse(saved["impact_pct"]) == "max(impact, reverse_impact)"
    assert saved["quote_status"].value == "verified" and saved["quote_full"].value is True
    assert b"MAX_SLIPPAGE_PCT = 1.0" in pinned("screen/strict/core/models.py", attempt["underlying"][4])
    assert MATCH.encode() in pinned("sample/first.py", attempt["pins"][1])
    match = STEPS.parents[1] / "watch_lots/match.py"
    content = match.read_bytes()
    assert match.resolve() == match and sha256(content).hexdigest() == MATCH
    m = defs(content, ["number", "frac", "fresh", "quality"],
             dict(math=math, F=Fraction, NATIVE="native", STABLE="stable", PROGRAMS=("token",)))
    obs = defs(pinned("diagnosis/observe.py", attempt["pins"][2]), ["infer", "price"],
               dict(f=SimpleNamespace(m=SimpleNamespace(number=m["number"]))))
    # Synthetic times, token labels, lot, sale and cost. Only the early-return
    # condition and stored impact expression are evaluated from the old reader.
    stop = compile(ast.Expression(nodes[411].test), "<entry cap>", "eval")
    maximum = compile(ast.Expression(saved["impact_pct"]), "<pair max>", "eval")
    high = math.nextafter(1.0, math.inf)
    cases = []
    for buy, sale, outcome in [(high, None, "buy_stop"), (1.0, 1.0, "priced"),
                               (0.25, high, "sale_hold"), (1.0, 3.25, "sale_hold")]:
        env = dict(impact=buy, reverse_impact=sale, MAX_SLIPPAGE_PCT=1.0)
        if eval(stop, env):
            assert outcome == "buy_stop" and sale is None
        else:
            c = dict(macro_at=90, btc_change_pct=0, sol_change_pct=0, volatility_pct=0,
                     migration_verified=True, quote_full=True, quote_status="verified",
                     quote_at=92, exit_quote_at=94, quote_mint_in_scope="asset", mint="asset",
                     pair="pool", quote_pool="pool", token_program="token", quote_mint="native",
                     dex_id="pumpswap", entry_quote_raw=600000, tokens_quote_raw=17,
                     return_quote_raw=590000, quote_usdc_price=None, impact_pct=eval(maximum, env))
            v = dict(quote_coverage=True, amount=0.60, plan=dict(amount=0.60))
            actual = m["quality"](v, c, Fraction(100))
            inferred = obs["infer"](c, 100, True, 600000, 15000)
            if outcome == "sale_hold":
                assert (actual, inferred) == ("later_invalid", "route_impact")
                assert classify(dict(quote=False, quote_reason="verified", inferred=inferred,
                                     macro_reason="route_impact")) == ("unpriced", "later_impact_rejection")
            else:
                assert (actual, inferred) == ("usable", "cost")
            assert obs["infer"](dict(c, quote_full=False), 100, True, 600000, 15000) == "route_verified"
            assert obs["infer"](dict(c, impact_pct=None), 100, True, 600000, 15000) == "route_other"
        cases.append(outcome)
    return dict(original_entry_sha256=ORIGINAL, quality_sha256=MATCH,
                synthetic_path_controls=cases, observed_later_sides=0,
                conditional_sale_side="Only on the original completed-pair code path")


def test_examples(classify):
    shown = StringIO()
    with redirect_stdout(shown):
        runpy.run_path(str(HERE / "reason.py"), run_name="__main__")
    assert shown.getvalue().splitlines() == [
        "missing unpriced missing_quote_evidence",
        "unsupported unpriced unsupported",
        "held unpriced later_impact_rejection",
        "unresolved unpriced unresolved_verified_status",
        "priced priced cost_rejection"]
    base = dict(quote=False, quote_reason="verified", inferred="route_impact")
    cases = [
        ({}, "missing_quality"),
        (base, "unresolved_verified_status"),
        (dict(base, quote_reason="other"), "unresolved_status"),
        (dict(base, quote_reason="other", inferred="route_missing"), "missing_status_inferred"),
        (dict(base, quote_reason="impact", impact_kind="missing"), "missing_impact"),
        (dict(base, quote_reason="impact", impact_kind="invalid"), "invalid_impact"),
        (dict(base, quote_reason="impact", impact_kind="unclear"), "unresolved_impact"),
        (dict(base, quote=True, principal=600000, amount=600000, back=600000), "inconsistent_projection"),
        (dict(base, quote=True, inferred="cost", principal=600000, amount=500000, back=700000), "inconsistent_projection"),
        (dict(base, back=999), "inconsistent_projection")]
    for row, expected in cases:
        assert classify(row) == ("unpriced", expected)
    return dict(printed=shown.getvalue().splitlines(), additional_cases=len(cases))


def main():
    assert sys.version_info[:2] == (3, 12) and __debug__
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    rows = json.loads(pinned("window/Rows.json", ROWS))
    counts = json.loads(pinned("window/Counts.json",
                               "a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7"))
    assert counts["rows"] == ROWS
    source = counts["study"]
    classify = runpy.run_path(str(HERE / "reason.py"))["classify"]
    tests = test_examples(classify)
    trace = impact_proof(classify)
    checks = {}
    for owner in OWNERS:
        path = HERE / owner / "audit.py"
        assert path.resolve() == path
        checks[owner] = runpy.run_path(str(path))["check"](rows)
    assert checks["critic"]["original_labels"] == source["all"]["reasons"]
    assert checks["critic"]["advanced"] == 0 and source["qualified"] == []
    ledger, later = [], []
    categories = Counter()
    for row in rows:
        evidence, diagnosis = classify(row)
        assert (evidence == "priced") == row["quote"]
        categories[diagnosis] += 1
        if row["quote_reason"] == "verified":
            idx = row["i"]
            if diagnosis == "later_impact_rejection":
                later.append(idx)
            ledger.append(dict(i=idx, nominal_micro=row["principal"], comparison=evidence,
                               diagnosis=diagnosis, observed_side=row["side"],
                               inferred_over_cap_side="sale" if idx in later else None))
    assert later == checks["critic"]["impact_held_indices"]
    assert len(ledger) == 17 and all(r["observed_side"] == "unknown" for r in ledger)
    assert categories == dict(safety_rejection=128, missing_recent_sale=14, impact_rejection=17,
                              impact_and_route=1, bridge_rejection=1, extra_asset_rejection=1,
                              later_impact_rejection=16, cost_rejection=1)
    assert rows == json.loads(pinned("window/Rows.json", ROWS))
    checks["execution"] = dict(trace=trace, tests=tests, observations=len(rows), labels=ledger,
                               label_counts=dict(categories), rows_sha256=ROWS, gained_approvals=0,
                               gained_comparisons=0, verified_trades=0, live_authority=False)
    return dict(contributors=len(checks), audit=checks)


if __name__ == "__main__":
    result = json.dumps(main(), sort_keys=True, allow_nan=False, ensure_ascii=True, indent=2)
    assert (HERE / "Results.json").read_bytes() == (result + "\n").encode("ascii")
    print("PIP-375 verified 179 rows, 17 status labels, 16 later impact holds, 1 cost hold, 0 advances.")
    print("Invented examples")
    print(*json.loads(result)["audit"]["execution"]["tests"]["printed"], sep="\n")
