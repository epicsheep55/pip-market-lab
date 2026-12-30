"""Offline check for Weekly.md. Run after the corresponding weekly-*.json exists.

    python -B same_decisions.py early recent
    python -B same_decisions.py 2021 2022 2023 2024 2025 2026 --check-only

Writes same-decisions-PERIOD.json beside this script unless --check-only is used.
The old cap selection already includes the original forecast and funding gates.
Never add an opportunity from a different scenario. Recheck affordability at
the decision and the delayed open for each scenario. Only retain compact price
observations for the selected dates, with at most two cached calendar months.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import weekly as w
import native as n
from native import S, T, L, U, ok

CASES = {**w.FILL, "sale_stress": n.Friction(extra=100)}
NAMES = (*w.WEEKS, *n.RULES[:3])


class MonthlyTape:
    """Look up only checksum-checked local archive files, with no client."""

    def __init__(self, early):
        self.early = early
        self.index = n.read("historical-index.json") if early else None
        self.month = lru_cache(maxsize=2)(self._month)

    def _month(self, month):
        if self.early:
            data, summary = w.o.one(month, client=None)
            ok(summary == self.index[month], "changed historical price archive " + month)
            return data
        if month == "2026-12":
            from tail import load_tail
            return load_tail(client=None)
        return w.spot.spool("SOLUSDC", month, net=None)

    def _bars(self, t):
        month = datetime.fromtimestamp(t, timezone.utc).date().isoformat()[:7]
        return self.month(month)

    def __contains__(self, t):
        return t in self._bars(t)

    def __getitem__(self, t):
        return self._bars(t)[t]


@dataclass(frozen=True)
class Observation:
    mark: float
    entry: float | None
    exit: tuple[int, float, str] | None


def observations(q, lo, hi, times):
    """Extract outcomes once in chronological order. They never select signals."""
    first = q[lo][0]
    values = {}
    for t in sorted(set(times)):
        ok(lo <= t and t + S + T <= hi and t % n.CH == 0, "invalid decision clock")
        ok(t - S in q, "missing decision mark for a cap-selected signal")
        mark = q[t - S][3]
        if t + S not in q:
            values[t] = Observation(mark, None, None)
        else:
            values[t] = Observation(mark, q[t + S][0], w.observed(q, t))
    final = q[hi - S][3] if hi - S in q else None
    return first, final, values


def replay(prices, signals, terms, *, fixed=None, source_pending=None):
    """Replay an ordered selection, without calling the forecast gate again.

    fixed maps primary closed dates to their exact original USDC principals.
    Stop this illustration if any of those sizes or trades cannot be funded.
    """
    first, final, values = prices
    initial = cash = math.floor((8 - .01 * first) * U + 1e-7)
    gas = 10_000_000
    ok(0 <= initial and initial / U + .01 * first <= 8 + 1e-9, "initial funds")
    ok(signals == sorted(set(signals)), "signals must be unique and ordered")
    if fixed is not None:
        ok(signals == sorted(fixed), "fixed principals do not match the trade dates")
    selected, closed, skipped = [], [], []
    pending = None
    last = -1
    for t in signals:
        if fixed is not None and skipped:
            break
        value = values[t]
        if t <= last:
            skipped.append(dict(t=t, reason="overlap"))
            continue
        pre, why = n.affordability(cash, gas, value.mark, terms.fee, full=terms.full)
        if not pre:
            skipped.append(dict(t=t, reason=why))
            continue
        selected.append(t)
        if value.entry is None:
            skipped.append(dict(t=t, reason="entry missing"))
            continue
        price = value.entry
        allowed, why = n.affordability(cash, gas, price, terms.fee, full=terms.full)
        if not allowed:
            skipped.append(dict(t=t, reason="changed " + why))
            continue
        u = fixed[t] if fixed is not None else allowed
        if u > allowed:
            skipped.append(dict(t=t, reason="fixed principal above cap"))
            continue
        ok(420_000 <= u <= 820_000 and u % 10_000 == 0, "invalid principal")
        if value.exit is None:
            pending = dict(at=t + S, cost=u)
            break
        end, sale, mode = value.exit
        ok(t + S < end <= t + S + T and end % S == 0, "exit clock")
        qty = math.floor(u / U / price * (1 - terms.bps / 1e4) * L)
        gross = math.floor(qty / L * sale * (1 - terms.bps / 1e4) * U)
        received = gross * (10_000 - terms.extra) // 10_000
        fee = terms.fee * (price + sale) / L
        cash += received - u
        gas -= 2 * terms.fee
        ok(qty > 0 and received >= 0 and cash >= 0 and gas >= 1_000_000, "settlement")
        closed.append(dict(signal=t, buy=t + S, sell=end, entry=price, exit=sale,
            reason=mode, principal=u, qty=qty, returned=received, fee=fee,
            net=(received - u) / U - fee,
            stress=(gross * 99 // 100 - u) / U - fee, cash_after=cash, gas_after=gas))
        last = end

    fees = sum(v["fee"] for v in closed)
    gains = [v["net"] for v in closed]
    ok(abs((cash - initial) / U - fees - sum(gains)) < 1e-8, "cash reconciliation")
    complete = not (pending or source_pending or (fixed is not None and skipped))
    return dict(
        n=len(closed), wins=sum(x > 0 for x in gains), selected=selected, closed=closed,
        skipped=skipped, counts=dict(Counter(v["reason"] for v in skipped)),
        pending=pending, source_pending=source_pending, complete=complete,
        cash=cash, gas=gas, pre=(cash - initial) / U, fees=fees,
        net=sum(gains) if complete else None,
        no_best=sum(gains) - max(gains, default=0) if complete else None,
        stress=sum(v["stress"] for v in closed) if complete else None,
        against_idle=(cash - initial) / U + (gas - 10_000_000) * final / L
                     if complete and final is not None else None)


def check_cap(cap, result):
    """Require an exact match, including denominations, timing, missing exits and fees."""
    for key in ("selected", "closed", "pending", "cash", "gas", "fees", "pre",
                "net", "stress", "no_best", "against_idle", "n", "wins"):
        ok(result[key] == cap[key], "primary ledger mismatch in " + key)
    post = {k: v for k, v in cap["counts"].items()
            if k == "entry missing" or k.startswith("changed ")}
    ok(result["counts"] == post, "primary post-selection exclusions mismatch")


def compare(row, prices):
    cap = row["cap"]
    signals = cap["selected"]
    sizes = {v["signal"]: v["principal"] for v in cap["closed"]}
    primary = replay(prices, signals, CASES["cap"], source_pending=cap["pending"])
    check_cap(cap, primary)
    delta, scenarios, fixed = {}, {}, {}
    for name, terms in CASES.items():
        if name in row:
            original = row[name]["selected"]
            delta[name] = dict(original=len(original),
                original_only=len(set(original) - set(signals)),
                cap_only=len(set(signals) - set(original)))
        scenarios[name] = primary if name == "cap" else replay(
            prices, signals, terms, source_pending=cap["pending"])
        frozen = replay(prices, sorted(sizes), terms, fixed=sizes, source_pending=cap["pending"])
        fixed[name] = {k: frozen[k] for k in
            ("n", "net", "fees", "complete", "pending", "skipped", "against_idle")}
    ok(fixed["cap"]["net"] == cap["net"], "primary principal mismatch")
    if fixed["sale_stress"]["complete"]:
        ok(fixed["sale_stress"]["net"] == cap["stress"], "fixed stress mismatch")
    return dict(name=row["name"], cap_selected=signals, cap_reconciled=True,
                original_selection=delta, same_decisions=scenarios, same_principal=fixed)


def audit(packet, q):
    period = packet["period"]
    lo, hi = w.calendar(period)
    ok((packet["start"], packet["end"]) == (lo, hi), "period mismatch")
    ok(packet["slots"] == w.schedule(lo, hi), "weekly clock changed")
    ok([v["t"] for v in packet["forecasts"]] == packet["slots"], "forecast clock")
    ok([r["name"] for r in packet["rows"]] == list(NAMES), "strategy roster")
    valid = {v["t"] for v in packet["forecasts"] if v["why"] == "ok"}
    for row in packet["rows"][:len(w.WEEKS)]:
        ok(set(row["cap"]["selected"]) <= valid, "cap selected an ineligible week")
    times = {t for row in packet["rows"] for t in row["cap"]["selected"]}
    prices = observations(q, lo, hi, times)
    for d in packet["forecasts"]:
        if d["t"] in times and d["why"] == "ok":
            ok(prices[2][d["t"]].mark == d["price"], "decision mark mismatch")
    return dict(period=period, start=lo, end=hi, unique_decisions=len(times),
        terms={name: asdict(case) for name, case in CASES.items()},
        units="USD for gains and fees, micro stablecoin for principal and cash, lamports for gas and qty",
        scope="Original cap-selected dates only. Recheck funding and resize at each delayed opening. "
              "Fixed principal uses only original closes and withholds net on a funding failure. "
              "Incomplete source selections or unpriced exits have no full-period net. "
              "The stress field applies 1% off gross proceeds once. The sale_stress case also "
              "carries that deduction through future balances and sizing.",
        rows=[compare(row, prices) for row in packet["rows"]])


def run(period, check_only):
    source = ROOT / ("weekly-" + period + ".json")
    if not source.is_file():
        raise FileNotFoundError(f"{source.name} is not available yet")
    w.plancheck()
    lock = n.read("weekly-lock.json")
    ok(lock["files"] == n.hashes(lock["files"]), "weekly model changed")
    raw = source.read_bytes()
    packet = json.loads(raw)
    ok(packet["period"] == period, "unexpected source period")
    tape = MonthlyTape(packet["start"] < n.stamp("2025-01-01"))
    try:
        report = audit(packet, tape)
    finally:
        tape.month.cache_clear()
    report["sha256"] = n.hashes(["weekly-lock.json", "tail.py", str(Path(__file__).resolve().relative_to(ROOT))])
    report["sha256"][source.name] = n.sha(raw)
    dest = HERE / ("same-decisions-" + period + ".json")
    if not check_only:
        ok(dest.resolve() == dest, "unsafe report path")
        n.write(str(dest.relative_to(ROOT)), report)
    print(period, "verified", len(report["rows"]), "primary ledgers",
          "(check only)" if check_only else dest.name)
    for row in report["rows"]:
        results = row["same_decisions"]
        values = ["%s=%s" % (k, f"{v['net']:+.5f}" if v["complete"] else "incomplete")
                  for k, v in results.items()]
        print(f"  {row['name']} ({len(row['cap_selected'])} decisions)", *values)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("periods", nargs="+", choices=w.PERIODS)
    parser.add_argument("--check-only", action="store_true", help="validate and print without writing")
    args = parser.parse_args()
    for period in args.periods:
        try:
            run(period, args.check_only)
        except (ValueError, KeyError, OSError) as exc:
            parser.error(f"{period}: {exc}")


if __name__ == "__main__":
    main()
