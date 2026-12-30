"""One deterministic offline comparison. Run with -B to keep shared files read-only."""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import native as n

PERIODS = ("dev", "a", "b", "ab", "dec")
BLOCKS = n.T // n.CH
HALF = BLOCKS // 2
assert BLOCKS == 12


def measure(changes):
    if len(changes) != BLOCKS or not all(map(math.isfinite, changes)):
        raise ValueError("Expected twelve finite log returns")
    gains = [x for x in changes if x > 0]
    total = math.fsum(gains)
    shares = [x / total for x in gains]
    effective = math.exp(-math.fsum(p * math.log(p) for p in shares)) if shares else 0.
    return dict(effective=effective, early=math.fsum(changes[:HALF]),
                late=math.fsum(changes[HALF:]), last=changes[-1],
                residual=math.fsum([*changes, -max(gains, default=0.)]))


def decision(q, t):
    # The close at t is unknown. The most recent bar opened at t - S.
    prices = [n.close6(q, t - j*n.CH) for j in range(BLOCKS, -1, -1)]
    stats = measure([math.log(b/a) for a, b in zip(prices, prices[1:])])
    turnover = q[t-n.S][4]
    checks = (("turnover", turnover >= 500),
              ("concentrated", stats["effective"] >= HALF),
              ("early", stats["early"] > 0),
              ("late", stats["late"] > 0),
              ("last", stats["last"] > 0),
              ("fragile", stats["residual"] > 0))
    reason = next((key for key, passed in checks if not passed), "candidate")
    return dict(signal=t, turnover=turnover, reason=reason, **stats)


def decisions(q, lo, hi):
    n.ok(lo % n.CH == hi % n.CH == 0 and hi > lo+n.T+n.S, "invalid period")
    for stamp in range(lo-n.T-n.S, hi, n.S):
        n.ok(stamp in q, "incomplete input at "+str(stamp))
    return [decision(q, t) for t in range(lo, hi-n.T-n.S+1, n.CH)]


def evaluate(period):
    q = n.tape(period)
    lo, hi = n.bounds(period)
    rows = decisions(q, lo, hi)
    ticks = [x["signal"] for x in rows if x["reason"] == "candidate"]
    cases = {key: n.path(q, ticks, lo, hi, fr) for key, fr in n.CASES.items()}
    primary = cases["primary"]
    summary = dict(n=primary["n"], wins=primary["win"], net=primary["net"],
                   stress=cases["stress"]["net"], no_best=primary["no_best"])
    return summary, dict(begin=lo, end=hi, decisions=rows, cases=cases,
                         candidates=len(ticks), score=n.score(cases),
                         interval=n.ci(primary["trades"], lo, hi))


def source_hashes():
    names = ("plan.md", "role.md", "relay.py", "test_relay.py")
    return {name: hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in names}


def write_once(name, obj):
    path = HERE/name
    payload = (json.dumps(obj, indent=2, allow_nan=False)+"\n").encode()
    if path.exists():
        n.ok(path.read_bytes() == payload, "changed result "+name)
    else:
        with path.open("xb") as stream:
            stream.write(payload)


def run():
    seal = json.loads((HERE/"commitment.json").read_bytes())
    n.ok(seal["sha256"] == source_hashes(), "frozen source mismatch")
    summaries = {}
    research = {}
    for period in PERIODS:
        summaries[period], report = evaluate(period)
        write_once("ledger-"+period+".json", report)
        research[period] = dict(candidates=report["candidates"], score=report["score"],
                                interval=report["interval"])
        del report
    dev_pass = summaries["dev"]["n"] >= 20 and research["dev"]["score"] > 0
    val_pass = all(summaries[p][key] > 0 for p in ("a","b") for key in ("net","stress","no_best"))
    summary = dict(name="Entropy relay",
                   method="Over 12 six-hour log returns require at least six effective positive contributors by Shannon entropy, both halves and last interval up, and positive residual without the largest gain.",
                   assumptions="Native SOL/USDC archived spot, $8 including 0.010 SOL, one delayed long at a time, 72h maximum, 12% stop and 18% target, 0.10% each way plus 50,000 lamports per leg. Stress removes an extra 1% of sale proceeds.",
                   limitations="Descriptive concentration only. Historical spot fills and temporary wrap recovery are assumed. Validation periods a and b overlap the continuous ab run. December is short.",
                   strategies_tested=1, periods=summaries, diagnostics=research,
                   development_pass=dev_pass, validation_pass=val_pass)
    write_once("summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
