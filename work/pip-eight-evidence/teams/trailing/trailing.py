"""One predeclared exit for the local native SOL/USDC replay. Offline only."""
import gc
import json
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import native as m

SEAL = json.loads((HERE / "seal.json").read_text(encoding="ascii"))
PLAN_BYTES = (HERE / "plan.json").read_bytes()
m.ok(SEAL["sha256"] == m.sha(PLAN_BYTES) ==
     "224f91f8952d53591d1ac037f66e5e462511fa110e317fb0d603c8c4bcb49e74",
     "trial definition changed")
PLAN = json.loads(PLAN_BYTES)
RULE = m.RULES.index("Broad momentum")
HARD = Decimal(100 - PLAN["exit"]["hard_loss_pct"]) / 100
ARM = Decimal(100 + PLAN["exit"]["arm_gain_pct"]) / 100
TRAIL = Decimal(100 - PLAN["exit"]["trail_pct"]) / 100
FIELDS = ("n", "wins", "net", "stress", "no_best")


def trailing_exit(q, entry, finish=None):
    """The entry open is known. Only fully elapsed bars ratchet the next stop."""
    m.ok(finish is None, "use the unmodified native hold benchmark")
    price = Decimal(str(q[entry][0]))
    stop = float(price * HARD)
    arm = float(price * ARM)
    reason = "hard"
    for t in range(entry, entry + m.T, m.S):
        _, high, low, close, _ = q[t]
        if low <= stop:
            return t + m.S, low, reason
        if high >= arm:
            stop = max(stop, float(Decimal(str(high)) * TRAIL))
            reason = "trail"
    return entry + m.T, close, "time"


def walk(q, ticks, lo, hi, case="primary"):
    """Use all of native.path with just its exit callback temporarily changed."""
    with patch.object(m, "exit_at", trailing_exit):
        return m.path(q, ticks, lo, hi, m.CASES[case])


def evaluate(period):
    q = m.tape(period)
    lo, hi = m.bounds(period)
    ticks = m.candidates(q, lo, hi)[RULE]
    cases = {name: walk(q, ticks, lo, hi, name) for name in m.CASES}
    primary = cases["primary"]
    hold = m.path(q, [lo], lo, hi, m.CASES["primary"], benchmark=True)
    native_trial = m.read("native-" + period + ".json")["trials"][RULE]
    m.ok(native_trial["counts"] == len(ticks), "entry candidates differ from native")
    reference = native_trial["primary"]
    report = dict(n=primary["n"], wins=primary["win"], net=primary["net"],
                  stress=cases["stress"]["net"], no_best=primary["no_best"])
    details = dict(begin=lo, end_exclusive=hi, bars=len(q), candidates=len(ticks),
                   cases=cases, idle_net=0, hold=hold,
                   native_fixed_exit={k: reference[k] for k in ("n", "win", "net")},
                   interval=m.ci(primary["trades"], lo, hi))
    return report, details


def save(filename, obj):
    path = HERE / filename
    blob = json.dumps(obj, allow_nan=False, indent=2).encode("utf-8") + b"\n"
    if path.exists():
        m.ok(path.read_bytes() == blob, "rerun changed " + filename)
    else:
        with path.open("xb") as out:
            out.write(blob)
    return m.sha(blob)


def main():
    summary = dict(
        name=PLAN["name"],
        method="Native broad momentum. Sell at the trigger bar low on a 12% hard stop or an 8% trail armed by a prior closed bar reaching +12%. No upside cap. Exit at 72 hours otherwise.",
        assumptions=PLAN["economics"] + " Enter one five-minute bar after signal. Primary route cost 0.10% each way. Temporary wrap recovered and USDC account in place.",
        limitations="Exploratory replay of previously examined periods. SOL/USDC candles are proxies. Stops can gap. No executable quotes, scanner approvals or future profits inferred. Combined and separate 2026 periods overlap.",
        strategies_tested=PLAN["strategies_tested"],
        periods={},
    )
    ledger = dict(seal=SEAL, source_sha256=m.hashes(
        ["native.py", "spot.py", "tail.py", "Native.md", "Protocol.md"]),
        model_sha256=m.sha(Path(__file__).read_bytes()),
        costs={k: vars(v) for k, v in m.CASES.items()}, periods={})
    for period in PLAN["periods"]:
        try:
            result, details = evaluate(period)
        except (OSError, KeyError, ValueError) as error:
            result = dict.fromkeys(FIELDS)
            details = dict(incomplete=str(error))
        print(period, result, details.get("incomplete", ""), flush=True)
        summary["periods"][period] = result
        ledger["periods"][period] = details
        gc.collect()
    print("ledger", save("ledger.json", ledger))
    print("summary", save("Summary.json", summary))


if __name__ == "__main__":
    main()
