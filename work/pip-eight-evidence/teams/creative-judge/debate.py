"""One SOL/USDC paper debate and its matched proposal-only control."""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE))
import native as m

S, CH, T, U, L = m.S, m.CH, m.T, m.U, m.L
FEE = 50_000
PERIODS = ("dev", "a", "b", "ab", "dec")
POLICIES = ("proponent", "judge")


def packed(value):
    return (json.dumps(value, indent=2, allow_nan=False) + "\n").encode("utf-8")


def save(name, value):
    path = HERE / name
    raw = packed(value)
    if path.exists():
        if raw != path.read_bytes():
            raise ValueError(f"{name} differs from the archived result")
    else:
        with path.open("xb") as stream:
            stream.write(raw)


def locked_inputs():
    files = ("debate.py", "prompts.md", "../../native.py", "../../Native.md",
             "../../spot.py", "../../tail.py")
    return {f: hashlib.sha256((HERE / f).read_bytes()).hexdigest() for f in files}


def freeze():
    save("freeze.json", dict(utc=int(time.time()), strategies_tested=2, files=locked_inputs()))


def proponent(q, t):
    """Only tape keys strictly before t may enter the debate."""
    p = q[t - S][3]
    if q[t - S][4] < 500:
        return None
    last = [q[k] for k in range(t - CH, t, S)]
    wick = min(x[2] for x in last)
    recent_high = max(x[1] for x in last)
    if 2 * p < recent_high + wick:
        return None
    previous = [q[k] for k in range(t - 5 * CH, t - CH, S)]
    support = min(x[2] for x in previous)
    if not wick < support < p:
        return None
    prior_high = max(q[k][1] for k in range(t - CH - T, t - CH, S))
    return dict(signal=t, close=p, low=wick, high=recent_high, support=support,
                prior_day_high=max(x[1] for x in previous), prior_72h_high=prior_high,
                recovery=min(prior_high, p * 1.18))


def downside(idea):
    width = idea["prior_day_high"] - idea["support"]
    vetoes = []
    if width <= 0:
        vetoes.append("flat_prior_day")
    elif idea["support"] - idea["low"] > 0.5 * width:
        vetoes.append("deep_breach")
    if idea["low"] <= 0.88 * idea["close"]:
        vetoes.append("retest_at_or_beyond_stop")
    return dict(retest=idea["low"], vetoes=vetoes)


def fees(idea, critique):
    p = idea["close"]
    # Independent screen on a reset $8 account. No use of the future fill price.
    cash = math.floor((8 - 0.010 * p) * U + 1e-7) / U
    cap = min(0.82, (cash + 0.010 * p) * 0.1)
    principal = math.floor(min(cash, cap - (m.TEMP + FEE) * p / L) * 100 + 1e-11) * 10_000
    if principal < 420_000:
        return dict(input_micro=principal, vetoes=["unaffordable"])
    qty = math.floor(principal / U / p * 0.999 * L)

    def scenario(exit_price):
        proceeds = math.floor(qty / L * exit_price * 0.999 * 0.99 * U)
        return (proceeds - principal) / U - (p + exit_price) * FEE / L

    up, down = scenario(idea["recovery"]), scenario(critique["retest"])
    return dict(input_micro=principal, recovery_net=up, retest_net=down,
                vetoes=[] if up > 0 else ["no_stressed_profit"])


def judge(critique, terms):
    vetoes = critique["vetoes"] + terms["vetoes"]
    if "recovery_net" in terms and terms["recovery_net"] < abs(terms["retest_net"]):
        vetoes.append("insufficient_reward")
    return dict(accept=not vetoes, vetoes=vetoes)


def review(q, t):
    idea = proponent(q, t)
    if idea is None:
        return None
    critique = downside(idea)
    terms = fees(idea, critique)
    return dict(idea=idea, skeptic=critique, fees=terms, judge=judge(critique, terms))


def calendar(q, lo, hi):
    if lo % CH or hi % CH or hi <= lo + T + S:
        raise ValueError("invalid time interval")
    for k in range(lo - T - CH, hi, S):
        if k not in q:
            raise ValueError(f"missing bar at {k}")
    return [r for t in range(lo, hi - T - S + 1, CH) if (r := review(q, t)) is not None]


def stats(paths):
    p = paths["primary"]
    return dict(n=p["n"], wins=p["win"], net=p["net"],
                stress=paths["stress"]["net"], no_best=p["no_best"])


def period(key):
    q = m.tape(key)
    lo, hi = m.bounds(key)
    decisions = calendar(q, lo, hi)
    ledger = dict(from_inclusive=lo, to_exclusive=hi, debate=decisions)
    summary = {}
    for policy in POLICIES:
        ticks = [r["idea"]["signal"] for r in decisions
                 if policy == "proponent" or r["judge"]["accept"]]
        paths = {k: m.path(q, ticks, lo, hi, case) for k, case in m.CASES.items()}
        ledger[policy] = dict(signals=ticks, cases=paths)
        summary[policy] = stats(paths)
    save(f"ledger-{key}.json", ledger)
    return summary


def describe(policy):
    j = policy == "judge"
    return dict(
        name="Four-role abstaining judge" if j else "Failed-breakdown proponent alone",
        method=("Require a 6h sweep and reclaim of the preceding 24h low with an upper-half close."
                + (" Veto deep breaches and require a stressed recovery to cover a retest."
                   if j else " Submit every proposal without debate.")),
        assumptions=("SOL/USDC, 6h decisions, last 5m turnover >= $500, $8 per path, 5m delay, "
                     "72h maximum, -12% stop, +18% target, native sizing and charges. "
                     "Net USD after trading fees. Stress deducts 1% extra on sales."),
        limitations=("Deterministic prompts, no LLM predictions. Historical paper fills only. "
                     "AB overlaps A and B. December is short."
                     + (" A fresh-account fee proxy and a retest scenario provide no loss bound." if j else "")),
        strategies_tested=2,
        periods={})


def run():
    lock = json.loads((HERE / "freeze.json").read_bytes())
    if lock["files"] != locked_inputs() or lock["strategies_tested"] != 2:
        raise ValueError("rules or native dependencies changed after lock")
    summaries = {p: describe(p) for p in POLICIES}
    for key in PERIODS:
        row = period(key)
        print(key, row, flush=True)
        for p in POLICIES:
            summaries[p]["periods"][key] = row[p]
    save("summary.json", summaries["judge"])
    save("proponent.json", summaries["proponent"])


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("Choose freeze or run.")
