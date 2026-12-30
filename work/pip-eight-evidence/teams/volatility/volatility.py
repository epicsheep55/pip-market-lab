"""An offline SOLUSDC range-compression experiment."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parents[1]
sys.path.insert(0, str(PARENT))
import native as n

PERIODS = ("dev", "a", "b", "ab", "dec")
ATR_BARS = 14
BOX_BARS = 4
LOOKBACK = ATR_BARS + BOX_BARS + 1
FILES = [HERE / "Protocol.md", HERE / "volatility.py", HERE / "test_volatility.py",
         *(PARENT / name for name in ("Protocol.md", "Native.md", "native.py",
                                       "spot.py", "tail.py"))]
NAME = "Compressed range breakout"
METHOD = ("At six-hour UTC closes, buy a close above the preceding 24h high if "
          "that day's high-low range was <= 2x the mean six-hour true range of "
          "the prior 14 bars and the breakout's true range is >= that mean. "
          "Require $500 last five-minute turnover. Enter five minutes later.")
ASSUMPTIONS = [
    "$8 per independent run, including 0.010 SOL for gas. One long at a time, "
    "no leverage. $0.42 minimum input, $0.82 or 10% of equity maximum including "
    "the entry fee and temporary wrap funding, whichever is lower.",
    "USDC at $1, existing USDC account, 754,475 lamports temporarily funded and "
    "recovered, 50,000 lamports network fee per leg and 0.10% haircut per leg. "
    "Stress removes a further 1% of sale proceeds.",
    "12% price stop filled at the bar low, 18% target filled at the lower of "
    "the target and bar close, stop first. Exit within 72h. Each period excludes "
    "signals without room for the entire delay and holding window.",
    "Realized P&L is in dollars after fees, excluding reserve appreciation. "
    "No-best subtracts the highest net trade without resizing later positions."
]
LIMITS = [
    "Historical Binance SOLUSDC bars are a price proxy. Network costs, route "
    "execution, deposit recovery and approvals are unverified.",
    "Repeated study of this same history makes the findings exploratory. "
    "The continuous period overlaps both individual validation blocks.",
    "A stop is a trigger. Bar lows and costs can make losses larger. "
    "The block bootstrap resamples realized days and does not correct for "
    "multiple experiments or establish predictive performance."
]


def hashes():
    return {p.relative_to(PARENT).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in FILES}


def save(name, value):
    dst = HERE / name
    n.ok(dst.resolve() == dst and dst.parent == HERE, "invalid destination")
    raw = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
    if dst.exists():
        n.ok(dst.read_bytes() == raw, "existing output changed: " + name)
    else:
        with dst.open("xb") as handle:
            handle.write(raw)


@dataclass(frozen=True)
class Bar:
    high: float
    low: float
    close: float
    tr: float


def bar(q, end):
    start = end - n.CH
    prior = q[start - n.S][3]
    rows = [q[k] for k in range(start, end, n.S)]
    high, low = max(x[1] for x in rows), min(x[2] for x in rows)
    return Bar(high, low, rows[-1][3], max(high, prior) - min(low, prior))


def signal(window, turnover):
    n.ok(len(window) == LOOKBACK, "wrong lookback")
    history, box, release = window[:ATR_BARS], window[ATR_BARS:-1], window[-1]
    atr = sum(b.tr for b in history) / ATR_BARS
    top, bottom = max(b.high for b in box), min(b.low for b in box)
    if (atr > 0 and turnover >= 500 and top - bottom <= 2 * atr
            and release.close > top and release.tr >= atr):
        return dict(atr=atr, high=top, low=bottom, close=release.close,
                    true_range=release.tr, turnover=turnover)
    return None


def candidates(q, lo, hi):
    n.ok(lo % n.CH == hi % n.CH == 0 and hi > lo + n.T + n.S, "interval")
    first = lo - LOOKBACK * n.CH - n.S
    for k in range(first, hi, n.S):
        if k not in q:
            raise ValueError(f"gap at Unix timestamp {k}")
    window = []
    events = []
    for t in range(lo - (LOOKBACK - 1) * n.CH, hi - n.T - n.S + 1, n.CH):
        window = (window + [bar(q, t)])[-LOOKBACK:]
        if t >= lo:
            evidence = signal(window, q[t - n.S][4])
            if evidence:
                events.append(dict(signal=t, **evidence))
    return events


def run(period):
    lo, hi = n.bounds(period)
    q = n.tape(period)
    events = candidates(q, lo, hi)
    ticks = [v["signal"] for v in events]
    cases = {key: n.path(q, ticks, lo, hi, costs) for key, costs in n.CASES.items()}
    base = cases["primary"]
    row = dict(n=base["n"], wins=base["win"], net=base["net"],
               stress=cases["stress"]["net"], no_best=base["no_best"])
    detail = dict(begin=lo, end=hi, candidates=events, cases=cases,
                  idle_net=0, hold=n.path(q, [lo], lo, hi, n.CASES["primary"], benchmark=True),
                  interval=n.ci(base["trades"], lo, hi), seed=n.SEED)
    return row, detail


def main():
    seal = json.loads((HERE / "freeze.json").read_bytes())
    n.ok(seal["files"] == hashes(), "frozen inputs changed")
    periods, ledger = {}, {}
    for period in PERIODS:
        periods[period], ledger[period] = run(period)
        print(period, periods[period], ledger[period]["interval"], flush=True)
    save("ledger.json", ledger)
    save("summary.json", dict(name=NAME, method=METHOD, assumptions=ASSUMPTIONS,
                              limitations=LIMITS, strategies_tested=1, periods=periods))


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        save("freeze.json", dict(utc=datetime.now(timezone.utc).isoformat(),
                                 files=hashes()))
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Use volatility.py [freeze]")
