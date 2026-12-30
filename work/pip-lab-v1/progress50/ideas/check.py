"""Common synthetic comparisons by the ideas lead. No prices or replay inputs."""

import ast
import builtins
import hashlib
import itertools
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
NAMES = "retest residual steady expansion recovery dip breadth downside".split()
TICKERS = "BNB BTC ETH SOL TAO XRP ZEC".split()
ALLOWED = ("abs all any bool dict enumerate float int len list max min range round "
           "set sorted str sum tuple zip").split()


def inspect_rule(name):
    path = ROOT / name / "rule.py"
    data = path.read_bytes()
    tree = ast.parse(data)
    function, = tree.body
    assert isinstance(function, ast.FunctionDef) and function.name == "choose"
    args = function.args
    assert [a.arg for a in args.args] == ["history", "original"]
    assert not (args.defaults or args.kwonlyargs or args.posonlyargs or
                args.vararg or args.kwarg or function.decorator_list)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Attribute, ast.Import, ast.ImportFrom,
                                     ast.Global, ast.Nonlocal, ast.Lambda)), name
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in ALLOWED
        if isinstance(node, ast.Constant):
            assert not isinstance(node.value, str)
    space = {"__builtins__": {key: getattr(builtins, key) for key in ALLOWED}}
    exec(compile(tree, str(path), "exec"), space)
    return space["choose"], hashlib.sha256(data).hexdigest()


def examples():
    flat = (100.0,) * 168
    def case(**overrides):
        return {ticker: overrides.get(ticker, flat) for ticker in TICKERS}

    yield "flat", case(), {}
    yield "support", case(BTC=flat[:-3] + (104., 101., 102.)), {
        "retest": "BTC", "steady": "BTC"}
    yield "laggard", case(ETH=flat[:-7] + (90.,) * 6 + (95.,)), {
        "residual": "ETH"}
    yield "two leaders", case(XRP=flat[:-2] + (102., 104.), ZEC=flat[:-1] + (110.,)), {
        "steady": "XRP", "downside": "ZEC"}
    burst = list(flat)
    burst[-18], burst[-11], burst[-1] = 106., 102., 105.
    yield "compression", case(TAO=tuple(burst)), {
        "expansion": "TAO", "steady": "TAO"}
    rebound = flat[:-7] + (90.,) * 6 + (101.,)
    yield "four rebounds", case(**dict.fromkeys(TICKERS[:4], rebound)), {
        "recovery": "BNB"}
    long_rise = ((90.,) * 18 + (100.,) * 48 + (102.,) * 48 +
                 (104.,) * 47 + (110.,) + (106.,) * 6)
    yield "dip", case(ZEC=long_rise), {"dip": "ZEC", "steady": "ZEC"}
    broad = flat[:-13] + (102.,) * 12 + (104.,)
    yield "broad rise", case(**dict.fromkeys(TICKERS, broad)), {
        "breadth": "BNB", "downside": "BNB"}
    yield "single rise", case(SOL=flat[:-1] + (101.,)), {
        "steady": "SOL", "downside": "SOL"}


def verify_rules():
    rules = {name: inspect_rule(name) for name in NAMES}
    checksums = {name: pair[1] for name, pair in rules.items()}
    receipt = ROOT / "Hashes.json"
    if receipt.exists():
        assert checksums == json.loads(receipt.read_text(encoding="utf-8"))
    signatures = {name: [] for name in NAMES}
    for label, history, expected in examples():
        assert list(history) == TICKERS
        assert all(len(series) == 168 and min(series) > 0 for series in history.values())
        for name, (choose, _) in rules.items():
            actual = choose(history.copy(), None)
            assert actual == expected.get(name), (label, name, actual, expected)
            signatures[name].append(actual)
    pairs = list(itertools.combinations(NAMES, 2))
    assert all(any(signature) for signature in signatures.values())
    assert all(signatures[x] != signatures[y] for x, y in pairs)
    for name in NAMES:
        print(name, *[entry or "-" for entry in signatures[name]])
    print(sum(map(len, signatures.values())), "choices matched,", len(pairs), "pairs distinguished")
    if sys.argv[1:] == ["--record"]:
        with receipt.open("x", encoding="utf-8") as out:
            json.dump(checksums, out, indent=2)
            out.write("\n")


def verify_handoff():
    saved = json.loads((ROOT / "Hashes.json").read_bytes())
    pinned = json.loads((ROOT.parent / "Freeze.json").read_bytes())["rules"]
    assert {key: value for key, value in pinned.items() if key.startswith("ideas/")} == {
        "ideas/" + key: value for key, value in saved.items()}
    review = (ROOT / "critic/results.txt").read_text(encoding="utf-8")
    assert dict(re.findall(r"^(\w+).*SHA256 ([a-f0-9]{64})$", review, re.M)) == saved
    print(len(saved), "rules match both operator and critic receipts")
    fields = "id team title step done total unit measure result challenge next file".split()
    rows = json.loads((ROOT / "Team.json").read_text(encoding="utf-8"))
    assert len(rows) == 10
    assert {row["id"] for row in rows} == set(NAMES + ["ideas", "critic"])
    assert sum(row["done"] for row in rows if row["id"] in NAMES) == 33228
    for row in rows:
        assert set(row) == set(fields)
        assert row["team"] == "ideas"
        assert 0 <= row["done"] <= row["total"]
        assert all(row[field] for field in fields if field not in ("done", "total"))
        assert row["file"] == ("Review.md" if row["id"] == "ideas" else row["id"] + "/Note.md")
        assert (ROOT / row["file"]).is_file()
    links = 0
    for path in [ROOT / row["file"] for row in rows] + [ROOT / "Next.md"]:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            assert (path.parent / target).is_file(), (path.name, target)
            links += 1
    print(len(rows), "contributors,", links, "links verified")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12)
    verify_rules()
    if "--handoff" in sys.argv:
        verify_handoff()
