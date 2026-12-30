"""One frozen causal SOLUSDC selector. Read local candles, write here only."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parents[1]
sys.path.insert(0, str(PARENT))
import native as N

WINDOW = 90 * N.D
WARM = 31 * N.D
LAG = N.T + N.S
PERIODS = ("dev", "a", "b", "ab", "dec")
PLAN = ("PLAN.md", "adaptive.py", "test_adaptive.py", "../../Native.md",
        "../../Protocol.md", "../../native.py", "../../spot.py", "../../tail.py")


def encoded(value):
    return json.dumps(value, indent=2, allow_nan=False, sort_keys=True).encode() + b"\n"


def save(file, raw):
    target = HERE / file
    if target.exists():
        N.ok(target.read_bytes() == raw, "different output " + file)
    else:
        with target.open("xb") as out:
            out.write(raw)


def hashes():
    return {f: hashlib.sha256((HERE / f).read_bytes()).hexdigest() for f in PLAN}


def freeze():
    save("freeze.json", encoded(dict(utc=datetime.now(timezone.utc).isoformat(), files=hashes())))


class Closed:
    """Policy may see only bars that closed by cutoff."""
    def __init__(self, tape, cutoff):
        self.tape, self.cutoff = tape, cutoff

    def __getitem__(self, k):
        N.ok(k + N.S <= self.cutoff, "future bar")
        return self.tape[k]


class Flat:
    """Artificial constant-price round trip at an already observed close."""
    def __init__(self, p):
        self.bar = (p, p, p, p, 1000.0)

    def __getitem__(self, unused):
        return self.bar


def reference(q, start):
    trial = N.path(q, [start], start, start + LAG, N.CASES["primary"])
    return trial["trades"][0] if trial["n"] else None


class Selector:
    def __init__(self):
        self.pending = None
        self.samples = [deque(maxlen=6) for _ in N.RULES]
        self.audit = []
        self.clock = None

    def settle(self, q, t):
        if self.pending is None:
            return
        start, tags = self.pending
        mature = start + LAG
        if t <= mature:
            return
        trade = reference(q, start)
        self.audit.append(dict(signal=start, tags=tags, maturity=mature,
                               observed=t, trade=trade))
        if trade is not None:
            N.ok(trade["sell"] <= mature < t, "unsettled reference")
            for tag in tags:
                self.samples[tag].append((mature, trade["net"]))
        self.pending = None

    def choose(self, q, t, tags):
        histories = {i: [(m, v) for m, v in self.samples[i]
                         if t - WINDOW <= m < t] for i in tags}
        eligible = [i for i in tags if len(histories[i]) >= 2]
        result = dict(signal=t, tags=tags, histories=histories, scores={},
                      prior=None, winner=None)
        if not eligible:
            return result
        prior = reference(Flat(q[t - N.S][3]), 0)
        if prior is None:
            return result
        result["prior"] = prior["net"]
        for i in eligible:
            obs = histories[i]
            result["scores"][i] = (sum(v for _, v in obs) + 2 * prior["net"]) / (2 + len(obs))
        winner = max(eligible, key=lambda i: (result["scores"][i], -i))
        if result["scores"][winner] > 0:
            result["winner"] = winner
        return result

    def step(self, tape, t, lo, hi):
        N.ok(self.clock is None or t > self.clock, "clock moved backward")
        self.clock = t
        q = Closed(tape, t)
        self.settle(q, t)
        boundary = lo if t < lo else hi
        if t + LAG > boundary:
            return None
        tags = tuple(N.flags(q, t))
        if not tags:
            return None
        decision = self.choose(q, t, tags) if t >= lo else None
        if self.pending is None:
            self.pending = t, tags
        return decision


def signal_log(q, lo, hi):
    start = lo - WARM
    for k in range(start - 30 * N.D - N.S, hi, N.S):
        if k not in q:
            raise ValueError("missing closed bar " + N.iso(k))
    selector = Selector()
    decisions = {}
    for t in range(start, hi, N.CH):
        row = selector.step(q, t, lo, hi)
        if row:
            decisions[t] = row
    selector.settle(Closed(q, hi), hi)
    N.ok(selector.pending is None, "unsettled observation")
    return decisions, selector.audit


def period(key, ledger):
    lo, hi = N.bounds(key)
    q = N.tape(key)
    decisions, audit = signal_log(q, lo, hi)
    selected = [t for t, d in decisions.items() if d["winner"] is not None]
    cases = {}
    for label, fr in N.CASES.items():
        r = N.path(q, selected, lo, hi, fr)
        trades = r.pop("trades")
        if label == "primary":
            r["interval"] = N.ci(trades, lo, hi)
        for trade in trades:
            d = decisions[trade["signal"]]
            rule = d["winner"]
            ledger.append(dict(period=key, case=label, family=N.RULES[rule],
                               score=d["scores"][rule], signal_utc=N.iso(trade["signal"]),
                               buy_utc=N.iso(trade["buy"]), sell_utc=N.iso(trade["sell"]),
                               **trade))
        cases[label] = r
    primary = cases["primary"]
    metrics = dict(n=primary["n"], wins=primary["win"], net=primary["net"],
                   stress=cases["stress"]["net"], no_best=primary["no_best"])
    details = dict(start=lo, stop=hi, cases=cases, idle_relative=0, selected=len(selected),
                   hold=N.path(q, [lo], lo, hi, N.CASES["primary"], benchmark=True),
                   opportunities=len(decisions), observations=len(audit))
    save(key + "-audit.json", encoded(dict(decisions=decisions, observations=audit)))
    return metrics, details


def main():
    import io
    frozen = json.loads((HERE / "freeze.json").read_bytes())
    N.ok(frozen["files"] == hashes(), "freeze mismatch")
    report = dict(
        name="Adaptive native rules with a cash option", strategies_tested=1,
        method="Choose the highest positive estimated dollar result among signaling native rules. "
               "Use each rule's last six matured observations in 90 days, at least two, "
               "plus two fee-paying flat-price observations. Sample one shared paper position "
               "at a time and wait strictly past its entire 72-hour window before learning.",
        assumptions="SOLUSDC 5-minute spot proxy. Independent $8 native budgets, 31-day warmup, "
                    "primary costs for training, identical decisions for every native cost case. "
                    "Stress adds a 1% sale haircut. Results in realized USD excluding reserve moves.",
        limitations="Reused historical periods, sparse and correlated tags, synthetic execution "
                    "and no evidence of live eligibility. Shadow positions reset their budget. "
                    "The continuous run overlaps both subperiods. Cost scenarios are not additional strategies.",
        periods={})
    details = {}
    ledger = []
    for key in PERIODS:
        try:
            metrics, details[key] = period(key, ledger)
        except (KeyError, FileNotFoundError, ValueError) as err:
            metrics = dict.fromkeys(("n", "wins", "net", "stress", "no_best"))
            details[key] = dict(incomplete=str(err))
            ledger = [row for row in ledger if row["period"] != key]
        report["periods"][key] = metrics
        print(key, metrics, flush=True)
    table = io.StringIO(newline="")
    keys = list(ledger[0]) if ledger else ["period", "case", "family", "signal", "buy", "sell", "net"]
    writer = csv.DictWriter(table, fieldnames=keys, lineterminator="\n")
    writer.writeheader()
    writer.writerows(ledger)
    save("trades.csv", table.getvalue().encode())
    save("comparisons.json", encoded(details))
    save("summary.json", encoded(report))


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        main()
    else:
        raise SystemExit("use freeze once, then run")
