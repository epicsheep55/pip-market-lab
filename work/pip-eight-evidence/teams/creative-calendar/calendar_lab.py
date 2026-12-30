"""Standalone public-data study. Reuses native arithmetic with an isolated holding horizon."""
from __future__ import annotations

from decimal import Decimal
import itertools
import json
from math import floor
from pathlib import Path
import sys
from types import FunctionType

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
import native as n

PLAN = "fe06e45038160afeac4cf3b57ae75c6e9450488e8f43172c06a60754da9f88d7"
HORIZON = 14*n.D
ARMS = ("calendar", "blind")


def override(fn, variables):
    """Share native code without changing any global in the native module."""
    return FunctionType(fn.__code__, {**fn.__globals__, **variables},
                        fn.__name__, fn.__defaults__, fn.__closure__)


exit14 = override(n.exit_at, {"T": HORIZON})
path14 = override(n.path, {"T": HORIZON, "exit_at": exit14})


def signal(q, t):
    # Deliberately exclude t and every later bar.
    close, quote = q[t-n.S][3:5]
    old = n.close6(q, t-56*n.D)
    weekly = n.close6(q, t-7*n.D)
    liquid = quote >= 500
    return dict(utc=n.iso(t), signal=t, close=close, close_56d=old,
                close_7d=weekly, turnover=quote, blind=liquid,
                calendar=(liquid and old < close < weekly))


def roster(q, lo, hi):
    # Require contiguous coverage including the warm-up and through the last exit.
    start = lo-56*n.D-n.S
    gaps = [k for k in range(start, hi, n.S) if k not in q]
    if gaps:
        return [], dict(valid=False, gaps=len(gaps), first_missing=n.iso(gaps[0]))
    clocks = [n.stamp(month+"-01") for month in
              n.months(n.iso(lo)[:7], n.iso(hi-1)[:7])]
    dates = [signal(q, t) for t in clocks if lo <= t and t+n.S+HORIZON <= hi]
    return dates, dict(valid=True, gaps=0, start=n.iso(start), end_exclusive=n.iso(hi),
                       bars=(hi-start)//n.S, scheduled=len(dates),
                       liquid=sum(d["blind"] for d in dates),
                       selected=sum(d["calendar"] for d in dates))


def matched(q, dates, lo, hi, trial):
    """Descriptive calendar comparison. No claims about random treatment assignment."""
    available = [d['signal'] for d in dates if d["blind"]]
    slots = sum(d["calendar"] for d in dates)
    out = dict(eligible=len(available), selected=slots, reference=trial["net"])
    if slots in (0, len(available)):
        return dict(**out, comparison="No alternate calendar at that turnover.")
    samples = []
    unpriced = 0
    # Each subset starts with its own $8 and reuses the primary execution model.
    for ticks in itertools.combinations(available, slots):
        alt = path14(q, ticks, lo, hi, n.CASES["primary"])
        if alt["n"] != slots:
            unpriced += 1
        else:
            samples.append(alt["net"])
    out.update(total=len(samples)+unpriced, blocked=unpriced)
    if unpriced or trial["n"] != slots:
        return dict(**out, comparison="At least one equal-count calendar was not fundable.")
    samples.sort()
    reference = trial["net"]
    n.ok(reference in samples, "actual calendar missing")
    return dict(**out, mean=sum(samples)/len(samples), median=n.median(samples),
                upper_inclusive=sum(v >= reference for v in samples)/len(samples),
                best=samples[-1], worst=samples[0], below_zero=sum(x < 0 for x in samples))


def audit(q, lo, hi, result, case):
    """Independent settlement and decimal-floor cross-check. Keeps native results unchanged."""
    cash = floor((8-.01*q[lo][0])*n.U+1e-7)
    gas = 10_000_000
    locked = False
    first = cash
    prior = lo-1
    unit_gaps = []
    for row in result["trades"]:
        buy, sell = row["buy"], row["sell"]
        n.ok(lo <= row["signal"] and prior < row["signal"] == buy-n.S and
             buy < sell <= min(hi, buy+HORIZON), "chronology")
        prior = sell
        price, sale = row["entry"], row["exit"]
        n.ok(price == q[buy][0], "buy price")
        expense = (case.fee+(0 if locked else n.TEMP))*price/n.L
        cap = min(.82, (cash/n.U + gas*price/n.L)*.1)
        n.ok(420000 <= row["cash_in"] <= cash and row["cash_in"] % 10000 == 0 and
             row["cash_in"]/n.U+expense <= cap+1e-12, "trade cap")
        if case.full:
            n.ok(.42+.00505*price <= cap, "full reserve")
        n.ok(gas - case.fee - (0 if locked else n.TEMP) >= 1_150_000, "reserve")
        deposit = n.TEMP if case.persist and not locked else 0
        if deposit:
            locked = True
        gas -= 2*case.fee+deposit
        cash += row["cash_out"] - row["cash_in"]
        n.ok(cash == row["cash_left"] and gas == row["gas_left"], "balances")
        fees = (price+sale)*case.fee/n.L
        net = (row["cash_out"]-row["cash_in"])/n.U-fees-deposit*price/n.L
        n.ok(abs(net-row["net"]) < 1e-12, "net")
        exact_raw = int(Decimal(row["cash_in"]*n.L*(10000-case.bps)) /
                        (Decimal(str(price))*n.U*10000))
        exact_out = int(Decimal(exact_raw*n.U*(10000-case.bps)*(10000-case.extra))
                        * Decimal(str(sale)) / (n.L*10000*10000))
        delta = exact_raw-row["raw"], exact_out-row["cash_out"]
        n.ok(all(abs(d) <= 1 for d in delta), "amount delta")
        if any(delta):
            unit_gaps.append(dict(buy=n.iso(buy), lamports=delta[0], micros=delta[1]))
    n.ok(abs((cash-first)/n.U - result["fees"]-result["locked"]-result["net"]) < 1e-10,
         "wallet reconciliation")
    return unit_gaps


def evaluate(period):
    q = n.tape(period)  # checksum-verified local cache only
    lo, hi = n.bounds(period)
    dates, cover = roster(q, lo, hi)
    report = dict(start=lo, end=hi, dates=dates, coverage=cover)
    if not cover["valid"]:
        return report
    report["initial_sol"] = .01
    report["initial_usdc"] = floor((8-.01*q[lo][0])*n.U+1e-7)/n.U
    report["passive"] = n.path(q,[lo],lo,hi,n.CASES["primary"], benchmark=True)
    for arm in ARMS:
        times = [d["signal"] for d in dates if d[arm]]
        rows = {name:path14(q, times, lo, hi, case) for name,case in n.CASES.items()}
        discrepancies = {name:audit(q,lo,hi,rows[name],case) for name,case in n.CASES.items()}
        rows["roundoff_check"] = {k:v for k,v in discrepancies.items() if v}
        primary = rows["primary"]
        rows["interval"] = n.ci(primary["trades"], lo, hi)
        # Apply an extra 1% to the already rounded sale amount, keeping all entries unchanged.
        fixed = sum((tr["cash_out"]*99//100-tr["cash_out"])/n.U
                    for tr in primary["trades"])
        rows["fixed_stress"] = primary["net"]+fixed
        report[arm] = rows
    report["matching"] = matched(q, dates, lo, hi, report["calendar"]["primary"])
    return report


def summary(periods, digest, role):
    is_filter = role == "calendar"
    out = dict(name="Monthly trend and pullback" if is_filter else "Blind monthly control",
        method=("Buy only on a 56-day gain and 7-day loss. " if is_filter else
                "Buy every liquid month. ")+"First of month 00:00 UTC. 14 days maximum.",
        assumptions="SOL/USDC spot, $8 with 0.010 SOL, $0.42 minimum, 10%/$0.82 cap, "
                    "one-bar delay, 10 bps each way, 50,000 lamports per leg, temporary wrap, "
                    "12% stop and 18% target.",
        limitations="Exploratory. Historical exchange prices, no Jupiter fill verification. "
                    "11 opportunities at most in January–November. No live change.",
        freeze_sha256=PLAN, ledger_sha256=digest, strategies_tested=int(is_filter),
        periods={}, coverage={})
    for period, data in periods.items():
        out["coverage"][period] = data["coverage"]
        row = data.get(role)
        values = dict.fromkeys(["n", "wins", "net", "stress", "no_best"])
        if row is not None:
            base = row["primary"]
            values.update(n=base["n"], wins=base["win"], net=base["net"],
                          stress=row["stress"]["net"], no_best=base["no_best"])
        out["periods"][period] = values
    return out


def save(name, data):
    dst = HERE/name
    n.ok(dst.resolve() == dst and dst.parent == HERE, "unsafe output")
    raw = json.dumps(data, sort_keys=True, allow_nan=False, indent=2).encode()+b"\n"
    if dst.is_file():
        n.ok(dst.read_bytes() == raw, "changed results for "+name)
    else:
        with dst.open("xb") as fp:
            fp.write(raw)
    return n.sha(raw)


def main():
    n.ok(n.sha((HERE/"Prespec.md").read_bytes()) == PLAN, "changed prespec")
    sources = {name:n.sha((HERE/name).read_bytes())
               for name in ("calendar_lab.py", "Prespec.md", "test_calendar.py")}
    sources.update(n.hashes(["native.py","spot.py","tail.py","Native.md","Protocol.md"]))
    save("freeze.json", sources)
    periods = {p:evaluate(p) for p in n.PERIODS}
    digest = save("ledger.json", dict(periods=periods, sources=sources))
    for role,filename in zip(ARMS, ["summary.json","control.json"]):
        report = summary(periods, digest, role)
        print(filename, save(filename, report), flush=True)
        for p,row in report["periods"].items():
            print(p,row,flush=True)
    print("ledger",digest)


if __name__ == "__main__":
    main()

