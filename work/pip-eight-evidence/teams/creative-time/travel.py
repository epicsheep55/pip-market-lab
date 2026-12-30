"""Offline, fixed-rule SOLUSDC replay using the shared execution model."""
from __future__ import annotations

from array import array
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import native as n
import machine
from native import S, CH, D, T, ok, sha

UNIT = 100_000_000
HISTORY = 7 * D
PLAN = "887f0a83ce598d3cda9e762356aaf4a72d47143458f2d79d503901c159f69abc"
NAME = "Turnover on the way back"
METHOD = ("Confirm a 3% rebound after a decline of at least 6%. Require less USDC "
          "turnover on the recovery than on the last descent through the same band.")
ASSUMPTIONS = ("Five-minute SOLUSDC closes over seven days, six-hour UTC decisions, "
               "$8 incl. 0.010 SOL, shared delayed entry, costs and 72-hour exits.")
LIMITATIONS = ("Turnover measures activity, not trade direction. Whole crossing bars can "
               "overshoot. Previously explored market periods and indicative prices only.")


def save(filename, record):
    """Keep outputs immutable. Identical replays verify the original output."""
    dst = HERE / filename
    ok(dst.resolve() == dst and dst.parent == HERE, "invalid destination")
    raw = n.dump(record)
    if dst.exists():
        ok(dst.read_bytes() == raw, "result mismatch " + filename)
    else:
        with dst.open("xb") as f:
            f.write(raw)
    return sha(raw)


def inputs():
    files = n.hashes(["Native.md", "native.py", "spot.py", "tail.py", "machine.py"])
    files.update({f: sha((HERE / f).read_bytes()) for f in ("plan.md", "travel.py", "test_travel.py")})
    files["timemachine.py"] = sha(machine.MFILE.read_bytes())
    ok(files["plan.md"] == PLAN, "plan changed")
    return dict(files=files, order=list(n.PERIODS), strategies_tested=1, method=METHOD)


def seal(name, data):
    dst = HERE / name
    when = json.loads(dst.read_bytes())["utc"] if dst.exists() else datetime.now(timezone.utc).isoformat()
    return save(name, dict(utc=when, **data))


def turn(prices, volume, start, end):
    """Indices run from start through end-1, with each price at its bar's close."""
    if volume[end-1] < 500 * UNIT:
        return "liquidity", None
    high = start
    low = None
    confirmed = None
    for i in range(start+1, end):
        close = prices[i]
        if low is None:
            if close >= prices[high]:
                high = i
            elif close * 100 <= prices[high] * 97:
                low = i
                confirmed = None
        elif close <= prices[low]:
            low = i
        elif close * 100 >= prices[low] * 103:
            confirmed = high, low, i
            high, low = i, None
    if confirmed is None or confirmed[2] < end - CH // S:
        return "no_fresh_recovery", None
    peak, trough, back = confirmed
    if prices[trough] * 100 > 94 * prices[peak]:
        return "shallow", None
    last = trough - 1
    while last > peak and prices[last] * 100 < prices[trough] * 103:
        last -= 1
    ok(prices[last] * 100 >= prices[trough] * 103, "missing crossing")
    down = sum(volume[last+1:trough+1])
    up = sum(volume[trough+1:back+1])
    if up >= down:
        return "turnover", None
    return "signal", (peak, last, trough, back, down, up)


def decisions(q, lo, hi):
    ok(lo % CH == hi % CH == 0 and hi > lo + T + S, "interval")
    base = lo - HISTORY
    prices, volume = array("q"), array("q")
    for k in range(base, hi, S):
        row = q.get(k)
        if not row or row[3] <= 0 or row[4] <= 0:
            raise ValueError("missing or inactive bar " + n.iso(k))
        prices.append(round(row[3] * UNIT))
        volume.append(round(row[4] * UNIT))
    counts = Counter()
    events = []
    for t in range(lo, hi-T-S+1, CH):
        end = (t-base) // S
        reason, event = turn(prices, volume, end-HISTORY//S, end)
        counts[reason] += 1
        if event:
            points = {name: dict(close_time=base+(i+1)*S, close=prices[i]/UNIT)
                      for name, i in zip(("peak", "crossing", "trough", "recovery"), event[:4])}
            events.append(dict(signal=t, **points, down_usdc=event[4]/UNIT, up_usdc=event[5]/UNIT,
                               latest_usdc=volume[end-1]/UNIT))
    return events, dict(counts)


def period(key):
    lo, hi = n.bounds(key)
    q = n.tape(key)
    events, counts = decisions(q, lo, hi)
    ticks = [x["signal"] for x in events]
    cases = {case: n.path(q, ticks, lo, hi, fr) for case, fr in n.CASES.items()}
    primary = cases["primary"]
    ci = n.ci(primary["trades"], lo, hi)
    row = dict(begin=lo, end_exclusive=hi, decisions=counts, events=events,
               cases=cases, ci95=ci, ci_includes_zero=ci[0] <= 0 <= ci[1],
               score=n.score(cases), cash_net=0,
               hold=n.path(q, [lo], lo, hi, n.CASES["primary"], benchmark=True))
    metrics = dict(n=primary["n"], wins=primary["win"], net=primary["net"],
                   stress=cases["stress"]["net"], no_best=primary["no_best"])
    return row, metrics


def run():
    ok((HERE / "freeze.json").is_file(), "freeze the plan before running")
    freeze = seal("freeze.json", inputs())
    ledger, metrics = {}, {}
    for key in n.PERIODS:
        ledger[key], metrics[key] = period(key)
        if key == "dev":
            development = seal("development.json", dict(freeze_sha256=freeze,
                result_sha256=sha(n.dump(ledger[key])), metrics=metrics[key],
                score=ledger[key]["score"], passed=metrics[key]["n"] >= 20 and ledger[key]["score"] > 0))
        print(key, metrics[key], ledger[key]["ci95"], flush=True)
    ab = metrics["ab"]
    passed = (metrics["a"]["net"] > 0 and metrics["b"]["net"] > 0 and ab["n"] >= 20
              and ab["stress"] > 0 and ab["no_best"] > 0)
    digest = save("ledger.json", dict(freeze_sha256=freeze, development_sha256=development,
                                      periods=ledger))
    summary = dict(name=NAME, method=METHOD, assumptions=ASSUMPTIONS, limitations=LIMITATIONS,
                   strategies_tested=1, periods=metrics, ledger_sha256=digest, freeze_sha256=freeze,
                   development_passed=json.loads((HERE / "development.json").read_bytes())["passed"],
                   validation_passed=passed)
    print("summary", save("summary.json", summary), flush=True)


def simulations():
    """Free the full source tape before calling the price simulator."""
    freeze = seal("freeze.json", inputs())
    raw = (HERE / "ledger.json").read_bytes()
    ledger = json.loads(raw)
    ok(ledger["freeze_sha256"] == freeze, "ledger mismatch")
    engine = machine.engine()
    seen = {}
    for key in ("ab", "b"):
        trades = ledger["periods"][key]["cases"]["primary"]["trades"]
        if not trades:
            continue
        trade = trades[0]
        signal = trade["signal"]
        if signal in seen:
            seen[signal]["periods"].append(key)
            continue
        q = n.tape(key)
        lo = signal - 60 * D
        events, counts = decisions(q, lo, signal)
        history = n.path(q, [e["signal"] for e in events], lo, signal, n.CASES["primary"])
        small = {t: q[t] for t in range(signal-61*D, signal+2*S, S)}
        del q
        out = machine.run_price(engine, small, signal)
        seen[signal] = dict(periods=[key], simulated=out, observed=trade, history=history,
                            history_counts=counts, pool_sha256=sha(n.dump(machine.pool(small, signal))))
        print(key, n.iso(signal), out, flush=True)
        del small
    print("simulations", save("simulations.json", dict(ledger_sha256=sha(raw), checks=list(seen.values()))))


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        print("freeze", seal("freeze.json", inputs()))
    elif sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:] == ["simulations"]:
        simulations()
    else:
        raise SystemExit("Specify freeze, run or simulations")
