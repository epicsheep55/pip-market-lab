"""Offline trial02 public-label checks, independent of the integration file."""
import ast
from decimal import Decimal, localcontext
from pathlib import Path
from runpy import run_path
import re

BASE = Path(__file__).resolve().parent
TRIAL = BASE.parent / "operator" / "trial02"


def need(ok, reason):
    if not ok:
        raise AssertionError(reason)


def check():
    program = ast.parse((BASE / "classify.py").read_bytes())
    for node in ast.walk(program):
        need(not isinstance(node, (ast.Import, ast.ImportFrom)), "classifier imported a module")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            need(node.func.id in {"type", "len", "bool", "int", "float", "round", "str", "_over_cap"},
                 "unexpected call")
    module = run_path(str(BASE / "classify.py"))
    classify = module["classify"]
    pre = run_path(str(BASE / "barriers/pre.py"))["check"]()
    post = run_path(str(BASE / "critic/post.py"))["check"]()
    public = (set(pre["labels"].values()) | set(post["exact"])) - {"verified"}
    need(public == set(module["_EXACT"]), "public vocabulary changed")
    need(classify("verified") == "unknown", "internal success")
    for text in public:
        got = classify(text)
        need(re.fullmatch("[a-z_0-9]{1,24}", got) and got != "unknown", "bad code")
        for invalid in (" " + text, text + " ", text + "\n", text + "\0", text + " · other",
                        text.swapcase(), text[:1] + "\u200b" + text[1:]):
            need(classify(invalid) == "unknown", "partial matching")

    class Trap(str):
        def __hash__(self):
            raise AssertionError("untrusted type evaluated")

    for invalid in [*post["hostile"], Trap("Two-way quote checked"), "x"*200000,
                    None, b"entry unavailable", 42, object()]:
        need(classify(invalid) == "unknown", "invalid input")
    for n in range(1000):
        for side in ("entry", "exit"):
            expected = side + "_http" if 100 <= n <= 599 and n not in (200, 400, 429) else "unknown"
            need(classify(f"{side} HTTP {n:03}") == expected, "HTTP ambiguity")

    trees = [ast.parse((TRIAL / source).read_bytes()) for source in
             ("agents/proof.py", "data/entry_quotes.py", "core/models.py")]
    chosen = [fn for tree in trees for fn in tree.body if
              (isinstance(fn, ast.FunctionDef) and fn.name in ("impact_text", "_impact"))
              or (isinstance(fn, ast.Assign) and ast.unparse(fn.targets[0]) == "MAX_SLIPPAGE_PCT")]
    env = dict(Decimal=Decimal, localcontext=localcontext, re=re, Unavailable=ValueError)
    exec(compile(ast.Module(chosen, []), "<inert formatter>", "exec"), env)
    env["_impact_text"] = env["impact_text"]
    need(env["MAX_SLIPPAGE_PCT"] == 1, "changed cap")
    count = 0
    for x in [1.0000000000000002, 1.0001, 1.004, 1.005, 1.0050000000000001, 1.01, 2, 99.999, 100]:
        text = env["impact_text"](float(x))
        need(classify(text + " on entry · exit quote skipped") == "entry_impact", "entry format")
        for side in ("entry", "exit"):
            for route in ("unsupported intermediate asset", "unsupported SOL bridge"):
                need(classify(f"{side} {route} · {text}") == side + "_bridge_impact", "bridge format")
        count += 5
    for ratio in ("0.010000000000000000000000000000001", "-0.010001", "0.01005", "0.023", "1.0"):
        with localcontext(prec=48):
            text = env["impact_text"](Decimal(ratio).copy_abs() * 100)
        for side, suffix in [("entry", " on entry · exit quote skipped"), ("exit", " on exit")]:
            need(classify("Jupiter estimate · " + text + suffix) == side + "_estimate_impact",
                 "preview precision")
            count += 1
    for places in (17, 38, 48, 49, 74):
        try:
            env["_impact"]({"priceImpact": Decimal("1." + "0" * (places - 1) + "1")})
        except ValueError as exc:
            for side in ("entry", "exit"):
                need(classify(side + " " + str(exc)) == side + "_impact", "exact precision")
                count += 1
        else:
            raise AssertionError("lost exact-decimal rejection")
    return dict(public_literals=len(public), altered_literals=7*len(public), http_checks=2000,
                impact_formats=count, inert_chart_cases=len(pre["chart_cases"]))


if __name__ == "__main__":
    print(check())
    for owner in ("barriers", "critic"):
        print(owner, run_path(str(BASE / owner / "compare.py"))["check"]())
