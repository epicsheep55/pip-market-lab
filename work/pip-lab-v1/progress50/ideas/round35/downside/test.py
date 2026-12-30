"""Challenge the actual exit evaluator with invented orders and prices only."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path


here = Path(__file__).resolve().parent
code = here.parent / "retest" / "exit_rule.py"
print("exit_rule.py SHA-256", sha256(code.read_bytes()).hexdigest())
target = run_path(str(code))
evaluate, Unpriced = target["evaluate"], target["Unpriced"]
source = run_path(str(here / "fixtures.py"))
fixture, hour, sale, stop = (source[n] for n in ("fixture", "hour", "sale", "STOP"))
checks = []
withheld = []


def check(label, test):
    if not test:
        raise AssertionError(label)
    checks.append(label)


def withhold(label, args):
    try:
        evaluate(*args)
    except Unpriced:
        checks.append(label)
        withheld.append(label)
        return
    raise AssertionError("Did not withhold " + label)


# Independent exact expected credits after sale tick and both commissions.
for close, micro, credit, action in (
    ("0.5010", 0, "0.4998996", "request"),
    ("0.5011", 0, "0.4999995", "keep"),
    ("0.5012", 0, "0.5000994", "keep"),
    ("0.5012", 200, "0.4998994", "request"),
):
    outcome, assessment = evaluate(*fixture(close, micro))
    expected = sale(8, "early", ".5050", micro) if action == "request" else (
        sale(25, "time", ".5200", micro))
    check(f"{close} {micro} assessment",
          assessment == dict(close=D(close), estimate=D(credit), status=action))
    check(f"{close} {micro} booked once", outcome == expected)

base = evaluate(*fixture())
check("no second fee on estimate", base[0]["net"] == D(".0038961"))
changed = fixture(seven=".4900", last=".4200")
changed[3][hour(5)]["close"] = ".5300"
check("neither fifth nor seventh close controls request", evaluate(*changed) == base)
check("future daily stop ignored", evaluate(*fixture(stop=9)) == base)
check("waiting-hour rebound cannot cancel", evaluate(*fixture(seven=".6000")) == base)
down, report = evaluate(*fixture(eight=".4400"))
check("opening changes receipt alone", report == base[1] and down == sale(8, "early", ".4400", 0))

for h in range(1, 7):
    out, mark = evaluate(*fixture(stop=h))
    check(f"touch at {h} preempts assessment", out == sale(h, "stop", stop, 0)
          and mark == dict(status="stopped", close="", estimate=""))
for h in (6, 7, 8):
    out, mark = evaluate(*fixture(stop=h, gap=".4000"))
    reason = "early" if h == 8 else "stop"
    check(f"gap and priority at {h}", out == sale(h, reason, ".4000", 0)
          and (mark["status"] == "stopped" if h == 6 else mark == base[1]))
check("hour 7 touch retains assessment", evaluate(*fixture(stop=7)) ==
      (sale(7, "stop", stop, 0), base[1]))
check("hour 8 low comes after opening", evaluate(*fixture(stop=8)) == base)
check("keep preserves later stop", evaluate(*fixture(".5011", stop=7))[0] ==
      sale(7, "stop", stop, 0))
check("keep uses daily opening before the low", evaluate(*fixture(".5011", last=".4100"))[0]
      == sale(25, "time", ".4100", 0))
above = fixture()
above[3][hour(6)]["low"] = str(stop + D(".000001"))
check("low just above threshold survives", evaluate(*above) == base)

# Halve unit prices and ticks, double units, preserve every monetary amount.
double = fixture(micro=200)
double[2]["tick"] = ".00005"
double[1]["units"] = "2"
for key in ("buy", "sell"):
    double[1][key] = str(D(double[1][key]) / 2)
for bar in double[3].values():
    for key in bar:
        bar[key] = str(D(bar[key]) / 2)
expected, mark = evaluate(*fixture(micro=200))
expected.update(units=D("2"), buy=expected["buy"]/2, sell=expected["sell"]/2)
mark["close"] /= 2
check("same money for two units, fixed fees once", evaluate(*double) == (expected, mark))

minimal = fixture()
for t in list(minimal[3]):
    if t > hour(8):
        del minimal[3][t]
minimal[3][hour(8)] = {"open": ".5050"}
check("no post-sale bars or sale-hour low and close", evaluate(*minimal) == base)
for h in (1, 6, 7):
    truncated = fixture(stop=h)
    for t in list(truncated[3]):
        if t > hour(h):
            del truncated[3][t]
    del truncated[3][hour(h)]["close"]
    check(f"no close or later bar after stop {h}", evaluate(*truncated) == evaluate(*fixture(stop=h)))
for h in range(1, 8):
    for field in ("low", "close"):
        broken = fixture()
        del broken[3][hour(h)][field]
        withhold(f"missing {field} at {h}", broken)
for h in (1, 8):
    broken = fixture()
    del broken[3][hour(h)]["open"]
    withhold(f"missing opening at {h}", broken)
for field in ("low", "close"):
    broken = fixture(".5011")
    del broken[3][hour(7)][field]
    withhold(f"keep needs waiting hour {field}", broken)
for h in (6, 7):
    broken = fixture(stop=h)
    del broken[3][hour(h)]["open"]
    withhold(f"stop needs opening at {h}", broken)
for field, value in (("close", "NaN"), ("low", "0")):
    broken = fixture()
    broken[3][hour(6)][field] = value
    withhold(f"invalid {field}", broken)
withhold("below venue minimum at sale", fixture(stop=8, gap=".0500"))
broken = fixture(stop=7)
broken[1]["exit"] = source["stamp"](6)
withhold("archived stop hour mismatch", broken)
broken = fixture(micro=200)
broken[1]["debit"] = "0.4999995"
withhold("omitted purchase charge", broken)

# A stale sale at the correct hour must fail revalidation against the gap.
stale = fixture(stop=7, gap=".4000")
stale[1].update(fixture(stop=7)[1])
withhold("stale stop despite correct hour", stale)
assert len(checks) == len(set(checks))
print(len(checks), "checks passed, including", len(withheld), "withheld invalid cases")
