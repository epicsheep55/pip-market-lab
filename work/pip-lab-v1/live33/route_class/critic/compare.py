"""Cross-check public labels with a separate inventory and the trial's pure formatters."""
import ast
from decimal import Decimal
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check():
    oracle = runpy.run_path(str(HERE / "post.py"))
    labels = oracle["check"]()
    classify = runpy.run_path(str(HERE.parent / "classify.py"))["classify"]
    expected = oracle["classify"]
    valid = {**labels["exact"], **labels["examples"]}
    valid.pop("verified")  # internal reader flag, never a public completion
    malformed = labels["hostile"] + ["verified"]
    for label, (_, leg) in valid.items():
        outcome = classify(label)
        require(re.fullmatch("[a-z][a-z0-9_]*", outcome) and outcome != "unknown", "missing label")
        if leg != "none" and label != "exit expired round trip":
            require(outcome.startswith(leg + "_"), "side changed")
        require((outcome == "complete") == (label == "Two-way quote checked"), "unsound completion")
        malformed.extend((label + " approved", " " + label, label + "\n", label + "\x00"))
    for label in malformed:
        require(classify(label) == "unknown", "unsafe classification")
    http = 0
    for side in ("entry", "exit"):
        for code in range(1000):
            label = f"{side} HTTP {code:03d}"
            target = side + "_http" if expected(label)[0] == "http" else "unknown"
            require(classify(label) == target, "HTTP mismatch")
            http += 1

    ns = dict(Decimal=Decimal, MAX_SLIPPAGE_PCT=1.0, Unavailable=ValueError)
    for file, name in (("agents/proof.py", "impact_text"), ("data/entry_quotes.py", "_impact")):
        tree = ast.parse((oracle["TRIAL"] / file).read_text(encoding="utf-8-sig"))
        node, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
        require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(node)), "import")
        exec(compile(ast.Module([node], []), name, "exec"), ns)
    ns["_impact_text"] = ns["impact_text"]
    actual = ns["impact_text"](1.004)
    preview = ns["impact_text"](Decimal("0.01004") * 100)
    require("1.004%" in actual and "1.00400%" in preview, "formatter changed")
    require(classify(actual + " on entry · exit quote skipped") == "entry_impact", "float format")
    require(classify("Jupiter estimate · " + preview + " on exit") == "exit_estimate_impact", "preview format")
    bare = 0
    for width in (17, 38, 41, 48, 49, 60):
        number = "1." + "0" * (width - 1) + "1"
        raw = json.loads('{"priceImpact":' + number + '}', parse_float=Decimal)
        try:
            ns["_impact"](raw)
        except ValueError as exc:
            text = "entry " + str(exc)
        else:
            raise ValueError("near-boundary decimal incorrectly accepted")
        require(expected(text) == ("impact_limit", "entry"), "oracle missed decimal")
        require(classify(text) == "entry_impact", "unexplained formatter disagreement")
        bare += 1
    return dict(public_labels=len(valid), hostile_rejected=len(malformed), http_codes=http,
                bare_exact_recognized=bare, false_completions=0)


if __name__ == "__main__":
    print(check())
