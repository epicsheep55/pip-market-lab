"""Synthetic ballots only. Parse the three reference constants without importing the reader."""
import ast
from itertools import product
from pathlib import Path
from runpy import run_path

here = Path(__file__).resolve().parent
check = run_path(str(here / "rule.py"))["check"]
ref = ast.parse((here.parents[3] / "watch_lots/match.py").read_text(encoding="utf8"))
defs = {node.targets[0].id: node.value for node in ref.body if isinstance(node, ast.Assign)}
names = defs["NAMES"].args[0].func.value.value.split()
veto = ast.literal_eval(defs["VETO"])
declines = ast.literal_eval(defs["DECLINES"])
assert len(names) == len(set(names)) == 12 and len(declines) == 3


def fixture(yes):
    return dict(reference_only=True, entered=False, approved=False, event="skip",
                roster="flip12-v1", votes=[dict(agent=n, vote="YES" if n in yes else "NO")
                                            for n in names],
                vetoes=[n for n in veto if n not in yes])


required = {"MIGRATION", *veto}
passed = 0
for bits in product((False, True), repeat=12):
    yes = {name for name, bit in zip(names, bits) if bit}
    x = fixture(yes)
    result = check(x)
    assert type(result) is tuple and all(type(r) is str and r for r in result)
    assert (result == ()) == (required <= yes and yes.isdisjoint(declines))
    passed += not result
    x["vetoes"] = [] if x["vetoes"] else [veto[0]]
    assert "reference_vetoes" in check(x)
assert passed == 64
good = fixture(required)
assert check(dict(good, votes=good["votes"][::-1])) == ()
bad = [None, [], False, {}]
bad.extend({k: v for k, v in good.items() if k != key} for key in good)
for k, vals in {
    "reference_only": (1, False), "entered": (0, True), "approved": (0, True),
    "event": ("entry", None), "roster": ("other", 12),
    "votes": (tuple(good["votes"]), good["votes"][1:], good["votes"] * 2,
              good["votes"][1:] + good["votes"][1:2]),
    "vetoes": (None, (), [{}], [veto[0], veto[0]]),
}.items():
    bad.extend(dict(good, **{k: v}) for v in vals)
for row in (None, {}, {"agent": names[0]}, {"agent": names[0], "vote": "NO", "x": 1},
            {"agent": [], "vote": "NO"}, {"agent": "OTHER", "vote": "NO"},
            {"agent": names[0], "vote": False}, {"agent": names[0], "vote": "no"}):
    bad.append(dict(good, votes=[row] + good["votes"][1:]))
for item in bad:
    assert check(item)
print("4096 ballots, 64 screen matches, 4096 inconsistent vetoes rejected,",
      len(bad), "malformed or non-reference records rejected, reordered ballots accepted")
