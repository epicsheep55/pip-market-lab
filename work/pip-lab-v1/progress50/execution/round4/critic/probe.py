"""Independent synthetic boundary tests. No market data, accounts or network."""
from decimal import Decimal as D
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_pair
sys.path.pop(0)
p, fresh = test_pair.p, test_pair.fixture
assert __debug__ and sys.flags.isolated and sys.flags.no_site
assert (p.REVIEW, p.ENTRY, p.EXIT) == (604800, 608400, 694800)
key = p.seal(fresh()["prior"])
good = ("fixture only", D(".61061"), D(".6154839"))
bad = ("rejected", None, None)
open_lot = ("unresolved", D(".61061"), None)
checks = {}

def verify(name, row, expected, used=None):
    assert name not in checks
    actual = p.check(row, key, set() if used is None else used)
    assert actual == expected, (name, actual, expected)
    checks[name] = actual[0]

verify("ordinary", fresh(), good)
verify("duplicate marked", fresh(), bad, {key[0]})
row = fresh()
row["prior"]["bars"]["BTC"][0] = (0, D("2.01"))
changed = p.seal(row["prior"])
assert changed[:2] == key[:2] and changed[2] != key[2]
registry = set()
verify("other valid prior same pick", row, bad, registry)
assert not registry
verify("original after rejected prior",fresh(),good,registry)

for kind in ("rolled forward", "duplicate", "short", "boolean"):
    row = fresh()
    tape = row["prior"]["bars"]["SOL"]
    if kind == "rolled forward":
        tape[:] = [(t+3600, c) for t,c in tape]
    elif kind == "duplicate":
        tape[-1] = tape[-2]
    elif kind == "short":
        tape.pop(71)
    else:
        tape[0] = (False, tape[0][1])
    try:
        p.seal(row["prior"])
    except ValueError:
        pass
    else:
        raise AssertionError(kind)
    verify(kind, row, bad)

for stage, due, reject in (("buy",608400,bad), ("sale",694800,open_lot)):
    for field, values in {
        "stamp": [due-1, due+1, due+3600, due*1000, float(due), D(due), True],
        "received": [due-1, due+3, due*1000, float(due), False],
        "units": [D(".60"), D(".62"), D("0"), D("61"), D(".611"), True, ".61"],
        "source": ["other"], "pair": ["SOL-USDC", "BTC-USDT"],
        "id": ["another"], "side": ["ask" if stage=="sale" else "bid"],
        "price": [D("Infinity"),D("sNaN"), D("-1"), None],
        "fee": [D(0), D("NaN")], "complete": [False,1],
        "available": [D(".60")],
    }.items():
        for i, value in enumerate(values):
            row = fresh()
            row[stage][field] = value
            verify((stage,field,i),row,reject)
    for lateness in (0, 2):
        row = fresh()
        row[stage].update(received=due+lateness, available=D(".61"))
        verify(("on boundary",stage,lateness), row, good)
    for label in ("missing", "malformed", "incorrect key"):
        row = fresh()
        if label == "missing":
            del row[stage]
        elif label == "malformed":
            row[stage] = []
        else:
            row[stage]["unknown"] = 1
        verify((stage,label),row,reject)

for i in (0,12,23):
    for change in ("missing", "wrong hour", "stop hit", "below stop", "just clear"):
        row = fresh()
        path = row["held"]["lows"]
        t, px = path[i]
        if change == "missing":
            path.pop(i)
        elif change == "wrong hour":
            path[i] = (t+3600,px)
        else:
            path[i] = (t,D({"stop hit":".85","below stop":".84","just clear":".86"}[change]))
        verify((i,change),row,good if change=="just clear" else open_lot)
for field, expected in (("complete",good),("buy",bad),("held",open_lot),("sale",open_lot)):
    row, used = fresh(), set()
    if field != "complete":
        del row[field]
    verify(("first",field),row,expected,used)
    assert used == {key[0]}
    verify(("retry",field),fresh(),bad,used)
# Correct the reported fee too, so a wrong fee cannot explain rejection.
for field, adjusted, expected in (("buy","1",bad),("sale","1.01",open_lot)):
    for qty in (D(".60"),D(".62")):
        row = fresh()
        row[field].update(units=qty, fee=D(adjusted)*qty*D(".001"))
        verify(("coherent size",field,qty),row,expected)
for leg in ("held","sale"):
    row = fresh()
    row[leg]["source"] = "different venue"
    verify(("wrong venue",leg),row,open_lot)
print(len(checks), "checks:", {s: list(checks.values()).count(s) for s in sorted(set(checks.values()))})

