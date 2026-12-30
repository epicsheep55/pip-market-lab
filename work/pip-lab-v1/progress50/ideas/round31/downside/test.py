"""PIP-343. Exercise the primary gate solely with invented hourly reviews."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path


path = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
evaluate = run_path(str(path))["evaluate"]
print("gate SHA-256", sha256(path.read_bytes()).hexdigest())
A, B = "BNB", "BTC"
checks = []


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    checks.append(label)


def arm(exit_hour, mills):
    return dict(status="ok", exit=exit_hour, net=Decimal(mills) / 1000)


def simulate(hours, pairs, other=()):
    reviews = [(d, B if d in other else A) for d in hours]
    offers = {}
    for d, s in reviews:
        for fee, row in zip((0, 200), pairs.get(d, ("close", "close")), strict=True):
            if row is not None:
                offers[d, s, fee] = dict(status=row) if isinstance(row, str) else row
    choices, evidence = evaluate(reviews, offers, 750)
    return {d: (choices[d], n, b * 1000, e * 1000, keep, action)
            for d, s, n, b, e, keep, action in evidence}


def prefix(result, end):
    # Exclude the postdecision observation status. Include all performance evidence.
    return [(d, *r[:-1]) for d, r in result.items() if d <= end]


hours = (0, 6, 12, 18, 24, 30)
seed = (arm(1, 4), arm(1, 3))


def trial(second):
    return simulate(hours, {0: seed, 6: second})


normal = trial((arm(12, 2), arm(24, 1)))
check("cold start still observes", normal[0] == ("", 0, 0, 0, 0, "paired"))
check("pending never blocks funded choice", all(
    normal[d] == (A, 1, 4, 3, 1, "busy") for d in (12, 18, 24)))
check("later arm visible only after sale hour", normal[30] == (A, 2, 6, 4, 1, "refused"))


class Unsettled(dict):
    def __getitem__(self, key):
        if key == "net":
            raise AssertionError("net fetched before both sales were visible")
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self[key] if key in self else default


guarded = simulate(hours[:-1], {0: seed, 6: (Unsettled(arm(12, 2)), Unsettled(arm(24, 1)))})
check("pending net not fetched", prefix(guarded, 24) == prefix(normal, 24))
for b, e in ((-5, 1), (2, -4), (-4, 1), (2, -3)):
    changed = trial((arm(12, b), arm(24, e)))
    check(f"net mutation {b,e} prefix", prefix(changed, 24) == prefix(normal, 24)
          and all(changed[t][-1] == normal[t][-1] for t in hours[:-1]))
    check(f"net mutation {b,e} then rejects", changed[30] == ("", 2, 4+b, 3+e, 0, "refused"))

early = trial((arm(12, -5), arm(18, -4)))
late = trial((arm(12, -5), arm(24, -4)))
check("future sale time invariant through hour 18", prefix(early, 18) == prefix(late, 18))
check("first divergence after earlier sale", early[24][0] == "" and late[24][0] == A)
check("swap which arm settles later", trial((arm(24, 2), arm(12, 1))) == normal)

fast = {0: seed, 6: (arm(7, -8), arm(7, -9)), 12: (arm(13, 2), arm(13, 1))}
fundable = simulate(hours, fast)
for fee in (0, 200):
    for why in ("close", "open"):
        pair = list(fast[6])
        pair[fee // 200] = why
        result = simulate(hours, fast | {6: pair})
        check(f"{fee} {why} eligibility prefix", prefix(result, 6) == prefix(fundable, 6)
              and fundable[6][-1] == "paired" and fundable[12][0] == "")
        check(f"{fee} {why} entire pair canceled", result[6][-1] == "refused"
              and result[12] == (A, 1, 4, 3, 1, "paired")
              and result[18][:5] == (A, 2, 6, 4, 1))

# Do not rebuild at the cutoff. Hour 6 overlaps the pair opened at hour 0.
clock = (0, 6, 30, 678, 696, 702, 708)
original = {0: (arm(18, 4), arm(24, 3)), 30: (arm(31, -2), arm(31, -2))}
history = simulate(clock, original | {6: (None, None)})
mutated = simulate(clock, original | {6: (arm(31, -20), arm(31, -21))})
check("skipped overlap stays skipped", history == mutated and history[6][-1] == "busy")
check("first pair predates cutoff but sale survives", history[678][:5] == (A, 2, 2, 1, 1))
check("lower bound inclusive", history[696][:5] == (A, 2, 2, 1, 1))
check("only old sale expires", history[702][:5] == ("", 1, -2, -2, 0))
check("last sale expires", history[708][:5] == ("", 0, 0, 0, 0))

restart = evaluate([(6, A)], {(0, A, 0): seed[0], (0, A, 200): seed[1],
                              (6, A, 0): arm(7, 1), (6, A, 200): arm(7, 1)}, 750)
check("reset ignores older offers", normal[6][0] == A and restart[0] == {6: ""})
check("blank and late need no offer", evaluate([(0, ""), (726, A)], {}, 750) ==
      ({0: "", 726: ""}, [(726, A, 0, 0, 0, 0, "late")]))
parallel = simulate((0, 6, 12, 18), {0: original[0], 6: (arm(7, 2), arm(7, 1))},
                    other=(6, 12))
check("independent asset clocks", parallel[6][-1] == "paired"
      and parallel[12][0] == B and parallel[18][0] == "")
try:
    simulate((0,), {0: (arm(1, 1), None)})
except ValueError:
    checks.append("missing required arm withheld")
else:
    raise AssertionError("missing required arm accepted")
print(len(checks), "causal checks passed")
