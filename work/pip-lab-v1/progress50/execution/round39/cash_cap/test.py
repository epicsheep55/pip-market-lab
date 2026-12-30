"""Paired null/omission interactions and partial preview projections, never a full build."""
import ast
import json
from copy import deepcopy
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
kit = here.parents[1] / "round37"
screen = here.parents[2] / "steps/screen"
rev = screen / "revision"


def read(path, digest):
    if path.resolve(strict=True) != path:
        raise ValueError("redirected file")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("unreviewed file")
    return ast.parse(raw)


read(kit / "check.py", "af7a0bcd881293bd40d8e565a6aa30c8dc54adcfba8040f1b3ff3713c78a0bd8")
read(kit / "seed.py", "64d599e1f2ca822f0b2b7fd54342d7c6840aed5b9ef0617f44b0cfee92a661cd")
driver = run_path(str(kit / "check.py"))
seed = run_path(str(kit / "seed.py"))["seed"]
original = driver["isolate"](screen / "before/data/entry_quotes.py", driver["ORIGINAL"])
revision = "f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035"
updated = driver["isolate"](rev / "data/entry_quotes.py", revision)
checks = 0
ABSENT = object()
def identity(row):
    return json.dumps([row[k] for k in ("candidate", "quantity", "buy", "sale", "prior_buy", "prior_sale")],
                      sort_keys=True, default=lambda x: {"$decimal": str(x)}, separators=(",", ":"))


prior = json.loads(driver["pinned"](kit / "Corpus.json", driver["CORPUS"]),
                   object_pairs_hook=driver["unique"])
old = {identity(row) for row in prior["cases"]}
seen = set()


def put(d, key, value):
    if value is ABSENT:
        d.pop(key, None)
    else:
        d[key] = value


def verify(row, before, after):
    global checks
    snapshot = deepcopy(row)
    seen.add(identity(row))
    for api, expected in ((original, before), (updated, after)):
        actual = driver["verdict"](api, row)[0]
        assert actual == ("keep" if expected else "hold"), (checks, actual, row["id"])
        assert row == snapshot
    checks += 1


def priced(side):
    row = seed("mixed", "keep", "consistent", "synthetic")
    q = row[side]
    src, raw = q["inputMint"], int(q["inAmount"])
    q.update(feeBps=100, feeMint=src, platformFee=dict(feeBps=100, amount=str(raw // 100)))
    q["routePlan"][0]["swapInfo"]["inAmount"] = str(raw - raw // 100)
    q["priceImpactPct"] = None
    q["routePlan"][0]["percent"] = None
    return row


for side in ("buy", "sale"):
    for primary, legacy, valid in [
        (ABSENT, "0.0025", True), (None, "0.0025", False),
        (D(".25"), ABSENT, True), (D(".25"), None, True),
        (ABSENT, None, False), (None, ABSENT, False),
    ]:
        row = priced(side)
        put(row[side], "priceImpact", primary)
        put(row[side], "priceImpactPct", legacy)
        verify(row, valid, valid)
    # Use an absent primary and a valid legacy ratio together with each fee shape.
    for i, (key, absent_result, null_result) in enumerate([
        ("platformFee", (True, True), (True, True)),
        ("amount", (True, True), (True, False)),
        ("feeBps", (False, False), (False, False)),
        ("feeMint", (True, True), (False, False)),
        ("percent", (True, True), (True, True)),
    ]):
        for value, outcomes in [(ABSENT, absent_result), (None, null_result)]:
            row = priced(side)
            q = row[side]
            del q["priceImpact"]
            q["priceImpactPct"] = f"0.003{i}"
            target = (q if key == "platformFee" else q["routePlan"][-1]
                      if key == "percent" else q["platformFee"])
            put(target, key, value)
            verify(row, *outcomes)
    for bad in ([], False, 0, "null"):
        row = priced(side)
        row[side]["platformFee"] = bad
        verify(row, False, False)
        row[side] = bad
        row["sale" if side == "buy" else "buy"]["priceImpactPct"] = None
        verify(row, False, False)
    # A zero rate suppresses endpoint validation. Equality alone is not type validation.
    for outer, nested, expected in [
        (False, 0, True), ([], [], True), ({}, {}, True), ("unknown", "unknown", True),
        (None, None, True), (False, "", False),
    ]:
        row = seed("zero", "keep", "consistent", "synthetic")
        row[side]["priceImpactPct"] = None
        row[side].update(feeBps=0, feeMint=outer, platformFee=dict(feeBps=0, feeMint=nested, amount="0"))
        verify(row, expected, expected)

print(checks, "mixed paired cases checked on both versions")
# Inspect the exact public caller selection without evaluating any asynchronous body.
orders = read(rev / "data/entry_quotes.py", revision)
leg, = [node for node in orders.body if getattr(node, "name", "") == "_leg"]
preview, = [node for node in leg.body if type(node) is ast.If and ast.unparse(node.test) == "preview_point"]
calls = {ast.unparse(n.func) for n in ast.walk(preview) if type(n) is ast.Call}
assert "_route" in calls and "route_preview.measure" in calls and "_screen_metadata" not in calls
assert type(preview.body[-1]) is ast.Return
reader = read(rev / "data/market_checks.py", "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107")
assert "if not isinstance(data, dict):" in ast.unparse(reader)

# Isolate only the route-plan projection. No instruction or account decoder runs.
routes = read(rev / "live/routes.py", "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047")
parts = [n for n in routes.body if type(n) is ast.FunctionDef and n.name in ("_require", "_amount", "_plan")]
assert len(parts) == 3 and all(not n.decorator_list for n in parts)
env = dict(__builtins__={}, dict=dict, type=type, int=int, str=str, len=len, tuple=tuple,
           ValueError=ValueError, re=re, _Leg=lambda *fields: fields)
exec(compile(ast.Module(parts, []), "<pure plan projection>", "exec"), env)
for side in ("buy", "sale"):
    for pct, keep in ((ABSENT, True), (None, True), (100, True), (99, False), ("100", False)):
        row = seed("mixed_path", "keep", "consistent", "synthetic")
        q = row[side]
        del q["priceImpact"]
        q["priceImpactPct"] = "0.0035"
        base = env["_plan"](q["routePlan"])
        put(q["routePlan"][0], "percent", pct)
        assert env["_plan"](q["routePlan"]) == base
        updated["_route"](SimpleNamespace(**row["candidate"]), q, q["inputMint"], q["outputMint"],
                          int(q["inAmount"]), int(q["outAmount"]))
        verify(row, True, keep)
print(checks, "paired cases total, including 10 preview projections and 4 divergent percent results")
print(len(seen), "unique inputs,", len(seen & old), "match prior corpus inputs")
assert len(seen) == checks == 70 and not (seen & old)
