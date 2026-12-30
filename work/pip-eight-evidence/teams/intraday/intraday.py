"""Frozen noon opening-range experiment. Use only the existing local archive."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parents[1]
sys.path.insert(0, str(PARENT))
import native as m

NAME = "SOL/USDC noon opening-range breakout"
HOLD = 12 * m.H
ORDER = ("dev", "a", "b", "ab", "dec")
SOURCE = ("PLAN.md", "intraday.py", "test_intraday.py")
COMMON = ("Protocol.md", "Native.md", "native.py", "spot.py", "tail.py")


def hashes():
    files = [HERE / x for x in SOURCE] + [PARENT / x for x in COMMON]
    return {x.name: m.sha(x.read_bytes()) for x in files}


def encode(obj):
    return (json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False) + "\n").encode("utf-8")


def save(name, obj):
    destination = HERE / name
    m.ok(destination.resolve().parent == HERE, "destination outside study")
    data = encode(obj)
    if destination.exists():
        m.ok(destination.read_bytes() == data, f"replay mismatch in {name}")
    else:
        with destination.open("xb") as out:
            out.write(data)
    return m.sha(data)


def freeze():
    m.ok(not any((HERE / f).exists() for f in ("freeze.json", "summary.json", "ledger.json")),
         "already frozen or evaluated")
    return save("freeze.json", {
        "name": NAME,
        "utc": datetime.now(timezone.utc).isoformat(),
        "strategies_tested": 1,
        "files_sha256": hashes(),
    })


def confirm():
    raw = (HERE / "freeze.json").read_bytes()
    m.ok(json.loads(raw)["files_sha256"] == hashes(), "study definition changed")
    return m.sha(raw)


def signal(bars, t):
    m.ok(t % m.D == 12 * m.H, "only noon UTC")
    first = [bars[k] for k in range(t - 2 * m.CH, t - m.CH, m.S)]
    second = [bars[k] for k in range(t - m.CH, t, m.S)]
    opening_high = max(x[1] for x in first)
    high, low = max(x[1] for x in second), min(x[2] for x in second)
    close = second[-1][3]
    first_usdc, second_usdc = (sum(x[4] for x in w) for w in (first, second))
    if (second[-1][4] >= 500 and close > opening_high and second_usdc > first_usdc
            and high > low and close >= low + 0.75 * (high - low)):
        return dict(signal=t, opening_high=opening_high, close=close, low=low, high=high,
                    first_usdc=first_usdc, second_usdc=second_usdc, last_usdc=second[-1][4])
    return None


def calendar(bars, lo, hi):
    m.ok(lo % m.D == hi % m.D == 0 and lo < hi, "invalid period")
    tape_hash = hashlib.sha256()
    for k in range(lo, hi, m.S):
        m.ok(k in bars and bars[k][4] > 0, "missing or empty bar " + m.iso(k))
        tape_hash.update(m.dump([k, bars[k]]))
    times = range(lo + 12 * m.H, hi - HOLD - m.S + 1, m.D)
    eligible = [s for t in times if (s := signal(bars, t)) is not None]
    return len(times), eligible, tape_hash.hexdigest()


@contextmanager
def twelve_hours():
    previous = m.T
    try:
        m.T = HOLD
        yield
    finally:
        m.T = previous


def study(bars, lo, hi):
    decisions, signals, tape_hash = calendar(bars, lo, hi)
    times = [s["signal"] for s in signals]
    with twelve_hours():
        cases = {k: m.path(bars, times, lo, hi, fr) for k, fr in m.CASES.items()}
        hold = m.path(bars, [lo], lo, hi, m.CASES["primary"], benchmark=True)
    for path in cases.values():
        m.ok(path["n"] + sum(path["skipped"].values()) == len(times), "missing trade")
        last_exit = lo - 1
        for tr in path["trades"]:
            m.ok(last_exit < tr["signal"] and tr["buy"] == tr["signal"] + m.S,
                 "overlap or bad delay")
            m.ok(tr["buy"] < tr["sell"] <= tr["buy"] + HOLD <= hi, "unfinished trade")
            last_exit = tr["sell"]
    p = cases["primary"]
    detail = dict(start_utc=m.iso(lo), end_exclusive_utc=m.iso(hi), bars=(hi-lo)//m.S,
                  tape_sha256=tape_hash, decisions=decisions, signals=signals,
                  cases=cases, cash_net=0, hold=hold,
                  primary_ci_95=m.ci(p["trades"], lo, hi, seed=19, nsim=10000))
    metrics = dict(n=p["n"], wins=p["win"], net=p["net"], stress=cases["stress"]["net"],
                   no_best=p["no_best"])
    return metrics, detail


def period(key):
    try:
        return study(m.tape(key), *m.bounds(key))
    except (KeyError, ValueError, OSError) as error:
        return (dict.fromkeys(("n", "wins", "net", "stress", "no_best")),
                {"unresolved": str(error)})


def replay():
    seal = confirm()
    summary = {
        "name": NAME,
        "method": ("At 12:00 UTC the last close must exceed the 00:00–06:00 high, lie in "
                   "the top quarter of the 06:00–12:00 range and confirm on greater "
                   "six-hour turnover. Require $500 in the last five minutes. Enter at "
                   "12:05, hold up to 12h with native 12% stop and 18% target."),
        "assumptions": ("One long at most. $8 includes 0.010 SOL. Native 10%/$0.82 cap, "
                        "$0.42 floor, 754475-lamport temporary wrap, 50000 lamports per leg, "
                        "0.10% per leg. Realized USD net excludes idle reserve drift. "
                        "Stress reruns the wallet with another 1% off sales."),
        "limitations": ("Historical Binance five-minute prices are proxies. Live route, "
                        "costs and authorizations are unverified. Existing research has "
                        "used these dates. Separate blocks reset funds. The continuous "
                        "run overlaps both blocks. December is short."),
        "strategies_tested": 1,
        "periods": {},
    }
    ledger = dict(freeze_sha256=seal, time_unit="Unix seconds UTC", cash_unit="micro USDC",
                  sol_unit="lamports", pnl_unit="USD", periods={})
    for key in ORDER:
        metrics, detail = period(key)
        summary["periods"][key] = metrics
        ledger["periods"][key] = detail
        print(key, metrics, detail.get("unresolved", ""), flush=True)
    m.ok(confirm() == seal, "study changed during replay")
    print("ledger", save("ledger.json", ledger))
    print("summary", save("summary.json", summary))


if __name__ == "__main__":
    m.ok(len(sys.argv) == 2 and sys.argv[1] in ("freeze", "run"), "use freeze or run")
    if sys.argv[1] == "freeze":
        print("freeze", freeze())
    else:
        replay()
