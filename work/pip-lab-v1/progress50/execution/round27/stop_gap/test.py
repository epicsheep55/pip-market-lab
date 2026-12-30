"""Synthetic cases only. Run with Python 3.12 -B -I -S test.py."""
import ast
from pathlib import Path
from runpy import run_path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
rule = run_path(str(here / "rule.py"))
check = rule["check"]
# Read the published vocabulary as text. Never run the prior diagnosis.
tree = ast.parse((here.parents[1] / "round26/diagnose.py").read_text("utf-8"))
tags, = [n.value for n in tree.body if isinstance(n, ast.Assign)
         and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "TAGS"]
literal, = [n.value for n in ast.walk(tags) if isinstance(n, ast.Constant) and type(n.value) is str]
allowed = set(literal.split()) | {"no_observation", "prior_leg_missing"}
assert allowed == rule["TAGS"]
count = 0


def expect(x, *codes):
    global count
    result = check(x)
    assert type(result) is tuple and result == codes, (result, codes)
    count += 1


def row():
    return {"screen": {"buy": {}, "sale": {}}, "missing": {"buy": None, "sale": None}}


expect(row())
expect({"screen": {"buy": None, "sale": None},
        "missing": {"buy": "timeout", "sale": "prior_leg_missing"}},
       "buy_missing_timeout", "sale_missing_prior_leg_missing")
expect({"screen": {"buy": None, "sale": None}, "missing": {"buy": None, "sale": None}},
       "buy_missing_unspecified", "sale_missing_unspecified")
for side in ("buy", "sale"):
    for tag in sorted(allowed):
        x = row()
        x["missing"][side] = tag
        expect(x, side + "_reason_conflict")
        x["screen"][side] = None
        expect(x, side + "_missing_" + tag)
    for text in ("", "TIMEOUT", "timeout ", "timeout\nraw", "unspecified", True, {}, [], 1):
        x = row()
        x["missing"][side] = text
        expect(x, side + "_reason_conflict", side + "_reason_invalid")
        x["screen"][side] = None
        expect(x, side + "_missing_unspecified", side + "_reason_invalid")
    x = row()
    del x["missing"][side]
    expect(x, "missing_schema")
    x["screen"][side] = None
    expect(x, "missing_schema", side + "_missing_unspecified")
    x = row()
    del x["screen"][side]
    expect(x, side + "_leg_invalid", side + "_missing_unspecified")
    for malformed in (0, False, "raw", []):
        x["screen"][side] = malformed
        expect(x, side + "_leg_invalid", side + "_missing_unspecified")
for value in ({"buy": None, "sale": None, "raw": "extra"}, 0, None, [], "raw"):
    expect({"screen": row()["screen"], "missing": value}, "missing_schema")
for value in (None, {}, False, [], "raw"):
    expect(value, "missing_schema", "buy_leg_invalid", "buy_missing_unspecified",
           "sale_leg_invalid", "sale_missing_unspecified")
print(len(allowed), "allowed categories,", count, "synthetic checks passed")
