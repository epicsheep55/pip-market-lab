"""Synthetic diagnostic ballot checks. Parse the archived names without running the reader."""
import ast
from itertools import product
from pathlib import Path
from runpy import run_path

here = Path(__file__).resolve().parent
check = run_path(str(here / "rule.py"))["check"]
source = (here.parents[3] / "watch_lots/match.py").read_text(encoding="utf8")
defs = {s.targets[0].id: s.value for s in ast.parse(source).body if isinstance(s, ast.Assign)}
names = defs["NAMES"].args[0].func.value.value.split()
veto = ast.literal_eval(defs["VETO"])
declines = ast.literal_eval(defs["DECLINES"])
assert len(names) == len(set(names)) == 12 and veto == ("RUG_GUARD", "MACRO_CHIEF")


def fixture(yes):
    return dict(event="skip", roster="flip12-v1", reference_only=True, entered=False,
                approved=False, votes=[{"agent": a, "vote": "YES" if a in yes else "NO"}
                                       for a in names], vetoes=[a for a in veto if a not in yes])


matches = [0, 0]
for bits in product((False, True), repeat=12):
    yes = {name for name, b in zip(names, bits) if b}
    x = fixture(yes)
    eligible = {"MIGRATION", "RUG_GUARD"} <= yes and yes.isdisjoint(declines)
    for stated in ([], [veto[0]], [veto[1]], list(veto)):
        result = check(dict(x, vetoes=stated))
        assert type(result) is tuple and all(type(code) is str and code for code in result)
        assert (result == ()) == (eligible and stated == x["vetoes"])
        if not result:
            matches[bool(stated)] += 1
assert matches == [64, 64]
x = fixture({"MIGRATION", "RUG_GUARD"})
assert check(dict(x, votes=x["votes"][::-1])) == ()
bad = [None, False, [], {}]
bad.extend({k: v for k, v in x.items() if k != missing} for missing in x)
for field, variants in {
    "reference_only": [False, 1], "entered": [True, 0], "approved": [True, 0],
    "event": ["entry", None], "roster": ["other", 12],
    "votes": [x["votes"][:-1], x["votes"] * 2, x["votes"][1:] + x["votes"][-1:],
              tuple(x["votes"])],
    "vetoes": [None, tuple(x["vetoes"]), [veto[1], veto[1]], [[]], ["MACRO"]],
}.items():
    bad.extend(dict(x, **{field: value}) for value in variants)
for row in (None, {}, {"agent": names[0]}, {"agent": names[0], "vote": "NO", "x": 0},
            {"agent": [], "vote": "NO"}, {"agent": "UNKNOWN", "vote": "NO"},
            {"agent": names[0], "vote": False}, {"agent": names[0], "vote": "no"}):
    bad.append(dict(x, votes=[row] + x["votes"][1:]))
assert all(check(case) for case in bad)
print("16384 combinations checked, 64 no-veto and 64 macro-veto matches,",
      len(bad), "malformed or incompatible records rejected, ballot reorder accepted")
