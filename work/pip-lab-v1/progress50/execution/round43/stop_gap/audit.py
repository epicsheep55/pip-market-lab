"""PIP-375. Inspect two sealed programs and classify invented messages. No data access."""
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps"
PINS = {
    "diagnosis/observe.py": "4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae",
    "window/read.py": "02dd7059a59f43c4b327493c3c4d99c96d2f3340e0b8a31e729b6bd1463eba97",
}


def _source(name):
    p = ROOT / name
    assert p.resolve() == p
    code = p.read_bytes()
    assert sha256(code).hexdigest() == PINS[name]
    return ast.parse(code)


def _mechanism():
    observer = _source("diagnosis/observe.py")
    window = _source("window/read.py")
    seal, = [node for node in window.body if isinstance(node, ast.Assign)
             and ast.unparse(node.targets[0]) == "EXPECTED"]
    assert ast.literal_eval(seal.value)[2] == PINS["diagnosis/observe.py"]
    obs = {n.name: n for n in observer.body if isinstance(n, ast.FunctionDef)}
    project, = [n for n in window.body if getattr(n, "name", None) == "project"]
    assert "d.annotate(log, r)" in ast.unparse(project)
    assert "r['base'] = {f.m.NATIVE: 'SOL', f.m.STABLE: 'USDC'}.get(c.get('quote_mint'), 'other')" in ast.unparse(project)
    assert "quote_reason=price(c.get('quote_status'))" in ast.unparse(obs["annotate"])
    assert "return 'route_' + price(c.get('quote_status') or 'missing')" in ast.unparse(obs["infer"])
    assert "return 'route_' + price(v)" in ast.unparse(obs["macro"])
    fn = obs["price"]
    assert not fn.decorator_list and not fn.args.defaults
    assert {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)} == {
        "str", "str(text or '').casefold"}
    assert all(not isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal))
               for n in ast.walk(fn))
    env = {"__builtins__": {"str": str}}
    exec(compile(ast.Module([fn], []), "<sealed price classifier>", "exec"), env)
    price = env["price"]
    examples = (
        (None, "other", "route_missing"),
        ("", "other", "route_missing"),
        (" ", "other", "route_other"),
        ("unmapped response", "other", "route_other"),
        ("verified ", "other", "route_other"),
        ("VeRiFiEd", "verified", "route_verified"),
        ("missing", "missing", "route_missing"),
        ("unavailable", "unavailable", "route_unavailable"),
        ("missing and unavailable", "missing", "route_missing"),
        ("invalid impact", "impact", "route_impact"),
        ("HTTP 400", "no_quote", "route_no_quote"),
        ("timed out", "timeout", "route_timeout"),
    )
    for value, expected, route in examples:
        assert price(value) == expected
        # Only the missing/unverified branch of infer(), excluding earlier tests.
        assert "route_" + price(value or "missing") == route
    return len(examples)


def check(rows):
    """Return anonymous aggregates. Supplied rows alone cannot identify the original text."""
    assert __debug__
    count = _mechanism()
    assert isinstance(rows, (list, tuple))
    for row in rows:
        assert type(row) is dict and type(row["quote"]) is bool
        assert row["base"] in {"SOL", "USDC", "other"}
        assert all(type(row[k]) is str for k in ("quote_reason", "macro_reason", "inferred"))
    other = [r for r in rows if r["quote_reason"] == "other"]
    missing = [r for r in other if r["inferred"] == "route_missing"]
    different = [r for r in rows if r["macro_reason"] != r["inferred"]]
    base = Counter(r["base"] for r in rows)
    assert sum(base.values()) == len(rows)
    result = dict(
        pinned_programs=len(PINS), synthetic_examples=count, rows=len(rows),
        bases=dict(sorted(base.items())), quote_other=len(other),
        quote_other_usable=sum(r["quote"] for r in other),
        quote_other_inferred_missing=len(missing),
        quote_other_recorded_missing=sum(r["macro_reason"] == "route_missing" for r in other),
        quote_other_both_missing=sum(r["macro_reason"] == "route_missing" for r in missing),
        quote_other_inferred_other=sum(r["inferred"] == "route_other" for r in other),
        quote_other_and_base_other=sum(r["base"] == "other" for r in other),
        macro_inference_mismatches=len(different),
        mismatches_with_quote_other=sum(r["quote_reason"] == "other" for r in different),
        original_status_recoverable=False,
    )
    assert result["quote_other_both_missing"] <= len(missing) <= len(other)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    return result


if __name__ == "__main__":
    import sys
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    control = dict(quote=False, quote_reason="other", macro_reason="route_missing",
                   inferred="route_missing", base="SOL")
    result = check([control, dict(control, base="other", inferred="route_other"),
                    dict(control, quote=True, quote_reason="verified", base="USDC",
                         inferred="approved", macro_reason="approved")])
    assert (result["quote_other"], result["quote_other_both_missing"],
            result["mismatches_with_quote_other"], result["quote_other_and_base_other"]) == (2, 1, 1, 1)
    print("Passed", result["synthetic_examples"], "invented status cases and three invented rows.")
