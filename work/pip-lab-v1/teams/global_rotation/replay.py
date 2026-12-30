"""Historical research only. Read the existing, pinned local archive, with no network."""
import csv
import datetime as dt
import hashlib
import io
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent.parent / "multi_asset"
RISK = {"EFA": .20, "EEM": .10, "VNQ": .15, "IWM": .10, "XLK": .10}
FIXED = dict(RISK, GLD=.10, IEF=.15, TIP=.10)
FUNDS = tuple(sorted([*FIXED, "SPY", "QQQ"]))
BASE = ("adaptive", "fixed", "hold", "half", "stocks", "bonds", "balanced", "cash", "spy", "qqq")
N = 126


def require(ok, text):
    if not ok:
        raise ValueError(text)


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def save(file, raw):
    dest = HERE / file
    require(dest.resolve() == dest and dest.parent == HERE, "unsafe path")
    if not dest.exists():
        with dest.open("xb") as output:
            output.write(raw)
    require(dest.read_bytes() == raw, "changed result " + file)


def csv_save(file, records):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    save(file, buf.getvalue().encode("ascii"))


def json_save(file, obj):
    save(file, (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii"))


def check_lock():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    lock = json.loads((HERE / "Freeze.json").read_bytes())
    for name, expected in lock["sha256"].items():
        f = (HERE if name == "Plan.md" else SRC) / name
        require(sha(f) == expected, "changed source " + name)
    md = json.loads((SRC / "Source.json").read_bytes())
    require(md["daily_sha256"] == lock["sha256"]["Adjusted.csv"], "calendar")
    require(md["source_sha256"] == lock["sha256"]["Daily.parquet"], "archive")
    require(md["sessions"] == 2902, "invalid sessions")
    return lock["sha256"]


HASHES = check_lock()
sys.path[:0] = [str(SRC), str(SRC / "vendor")]
import engine
import duckdb


def load():
    require(duckdb.__version__ == "1.4.4", "reader version")
    with (SRC / "Adjusted.csv").open("r", encoding="ascii", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {r["Date"]: r for r in rows}
    require(len(expected) == len(rows) == 2902, "duplicate calendar")
    require(list(expected) == sorted(expected), "calendar order")
    shared = sorted(set(FUNDS) & set(rows[0]))
    require(len(shared) == 8 and set(FUNDS) - set(shared) == {"VNQ", "TIP"}, "coverage")
    con = duckdb.connect(":memory:", config={
        "allow_unsigned_extensions": "false", "autoinstall_known_extensions": "false",
        "autoload_known_extensions": "false", "threads": "2"})
    try:
        view = con.read_parquet(str(SRC / "Daily.parquet"))
        records = view.project("Date," + ",".join(FUNDS)).fetchall()
    finally:
        con.close()
    byday, skipped, matched = {}, [], 0
    for date, *marks in records:
        day = date.date().isoformat()
        if day < "2014-12-31" or day > "2026-07-17":
            continue
        if day not in expected:
            require(all(x is None or not math.isfinite(x) for x in marks), "unexpected date " + day)
            skipped.append(day)
            continue
        require(day not in byday, "duplicate session " + day)
        p = dict(zip(FUNDS, marks, strict=True))
        for k, x in p.items():
            require(x is not None and math.isfinite(x) and x > 0, "missing price " + day + " " + k)
            if k in shared:
                require(float(expected[day][k]) == x, "incorrect shared price " + k)
                matched += 1
        byday[day] = p
    require(set(expected) == set(byday) and matched == 23216, "incomplete calendar")
    observations = [(day, byday[day]) for day in expected if day < "2026-07"]
    spans = defaultdict(list)
    for d, p in observations:
        if d >= "2016-01":
            spans[d[:7]].append((d, p))
    require(len(spans) == N and sum(map(len, spans.values())) == 2637, "scored sessions")
    require(all(len(m) > 15 for m in spans.values()), "short month")
    stats = dict(first=min(expected), last=max(expected), required=len(expected), missing=0,
                 non_session_null_rows=skipped, exact_shared_checks=matched, funds=FUNDS,
                 july_excluded=2902-len(observations), scored_sessions=sum(map(len, spans.values())),
                 warmup_sessions=len(observations)-sum(map(len, spans.values())),
                 scored_first=next(iter(spans.values()))[0][0], scored_last=observations[-1][0],
                 parquet=HASHES["Daily.parquet"], csv=HASHES["Adjusted.csv"])
    return observations, list(spans.values()), stats


def decision(hist):
    require(len(hist) == 127, "bad window")
    origin = hist[0][1]
    scores = [math.fsum(w * p[k] / origin[k] for k, w in RISK.items()) for _, p in hist]
    draw = 1 - scores[-1] / max(scores)
    trigger = scores[-1] <= .9 * max(scores)
    positive = hist[-1][1]["IEF"] > hist[-64][1]["IEF"]
    weights = dict(FIXED)
    if trigger:
        weights.update({k: v / 2 for k, v in RISK.items()})
        if positive:
            weights["IEF"] += .325
    return weights, {"through": hist[-1][0], "from_date": hist[0][0], "drop": draw,
                     "bond_up": int(positive), "state": ("bonds" if positive else "cash") if trigger else "normal"}


def targets(days, spans):
    index = {d: i for i, (d, p) in enumerate(days)}
    plans = defaultdict(list)
    trigger_log = []
    stocks = {k: w/.65 for k, w in RISK.items()}
    bonds = {"IEF": .60, "TIP": .40}
    half = dict(FIXED)
    half.update({k: w/2 for k, w in RISK.items()})
    blend = {**{k: .60*w for k, w in stocks.items()}, **{k: .40*w for k, w in bonds.items()}}
    for month in spans:
        first = month[0][0]
        i = index[first]
        adaptive, info = decision(days[i-127:i])
        require(info["through"] < first, "decision after entry")
        trigger_log.append(dict(month=first[:7], first=first, **info))
        templates = dict(adaptive=adaptive, fixed=FIXED, hold=FIXED, half=half, stocks=stocks,
                         bonds=bonds, balanced=blend, cash={}, spy={"SPY": 1.}, qqq={"QQQ": 1.})
        for key in ("adaptive", "fixed"):
            for s in sorted(FIXED):
                templates[f"{key}_no_{s}"] = {k: v for k, v in templates[key].items() if k != s}
        for name, w in templates.items():
            require(all(v > 0 for v in w.values()) and math.fsum(w.values()) <= 1+1e-12, "leverage")
            require(name in ("spy", "qqq") or not set(w) & {"SPY", "QQQ"}, "unintended US benchmark")
            plans[name].append(dict(sorted(w.items())))
    require(len(plans) == 26 and all(len(p) == N for p in plans.values()), "plan count")
    return plans, trigger_log


class Account(engine.Balance):
    """Same accounting as the original comparison. Buy and hold skips intermediate orders."""
    def __init__(self, strategy, cost, mode, trace):
        super().__init__(cost, mode)
        self.hold = strategy == "hold"
        self.trace = trace
        self.byfund = defaultdict(lambda: Counter(buys=0, sales=0, paid_in=0., proceeds=0., fees=0.))
        self.peak_date = "opening"
        self.dd_pair = ("opening", "opening")

    def track(self, before, p, action):
        for k in sorted(set(before) | set(self.positions)):
            change = self.positions.get(k, 0.) - before.get(k, 0.)
            if change == 0:
                continue
            gross = abs(change) * p[k]
            fee = self.flat + self.rate * gross
            rec = self.byfund[k]
            rec["fees"] += fee
            rec[action] += 1
            if action == "buys":
                rec["paid_in"] += gross + fee
            else:
                rec["proceeds"] += gross - fee

    def sell(self, p, w):
        if self.hold and w and self.positions:
            return 0
        before = self.positions.copy() if self.trace else None
        n = super().sell(p, w)
        if self.trace:
            self.track(before, p, "sales")
        return n

    def buy(self, p, w):
        if self.hold and self.positions:
            return
        before = self.positions.copy() if self.trace else None
        super().buy(p, w)
        if self.trace:
            self.track(before, p, "buys")

    def net_if_closed(self, p):
        value = super().net_if_closed(p)
        if self.trace:
            equity = value + self.total_paid
            if equity > self.peak:
                self.peak_date = self.dates[id(p)]
            elif 1-equity/self.peak > self.drawdown:
                self.dd_pair = (self.peak_date, self.dates[id(p)])
        return value


def account(spans, plans, key, cost, mode, start, stop, trace=False):
    if not trace and key != "hold":
        results, _ = engine.run(spans, plans, key, cost, mode, start, stop-start)
        return results, [], []
    bal = Account(key, cost, mode, trace)
    log = []
    labels = dict(strategy=key, cost=cost, mode=mode)
    for j in range(start, stop):
        if trace:
            bal.dates = {id(p): d for d, p in spans[j]}
        rec = bal.run_month(spans[j], plans[key][j], j == stop-1)
        log.append(dict(**labels, **rec))
    sums = {k: sum(m[k] for m in log) for k in ("paid", "net", "turnover", "fees", "buys", "sales", "closures")}
    require(not bal.positions and abs(bal.cash+sums["paid"]-40000-sums["net"]) < 1.e-6, "exit failed")
    result = dict(**labels, start=log[0]["month"], end=log[-1]["month"], months=len(log),
                  cash=bal.cash, **sums, drawdown=bal.drawdown, loss_months=sum(m["net"] < 0 for m in log),
                  goal_months=sum(m["net"] >= 4000 for m in log), full_payouts=sum(m["paid"] == 4000 for m in log))
    if key == "hold" and mode == "retain":
        require(result["buys"] == result["sales"] == result["closures"] == 8, "passive turnover")
    assets = []
    if trace:
        result.update(peak_day=bal.dd_pair[0], trough_day=bal.dd_pair[1])
        for k, r in sorted(bal.byfund.items()):
            assets.append(dict(**labels, symbol=k, **r, contribution=r["proceeds"]-r["paid_in"]))
        for k in ("fees", "buys", "sales", "net"):
            heading = "contribution" if k == "net" else k
            require(abs(sum(a[heading] for a in assets)-result[k]) < 1.e-5, "attribution mismatch " + k)
        require(abs(sum(r["net"] for r in log)-result["net"]) < 1.e-6, "income mismatch")
    return result, log, assets


def run():
    days, spans, stats = load()
    plans, states = targets(days, spans)
    ranking = sorted(FIXED, key=lambda k: (-spans[-1][-1][1][k]/spans[0][0][1][k], k))
    stats.update(standalone_order=ranking, states=Counter(s["state"] for s in states),
                 first_ticket_on_8=max(plans["adaptive"][0].values())*8)
    json_save("Coverage.json", stats)
    csv_save("Signals.csv", states)
    csv_save("Targets.csv", [dict(strategy=k, month=span[0][0][:7], symbol=symbol, weight=value)
                             for k, plan in plans.items() for span, w in zip(spans, plan, strict=True)
                             for symbol, value in w.items()])
    accounts, months, funds, starts, segments = [], [], [], [], []
    for key in plans:
        for cost in engine.COST:
            for mode in ("retain", "pay"):
                total, log, attrib = account(spans, plans, key, cost, mode, 0, N, True)
                accounts.append(total)
                months.extend(log)
                funds.extend(attrib)
                for begin, end in ((0, 60), (60, N)):
                    segments.append(account(spans, plans, key, cost, mode, begin, end)[0])
    csv_save("Accounts.csv", accounts)
    csv_save("Months.csv", months)
    csv_save("Attribution.csv", funds)
    csv_save("Segments.csv", segments)
    for key in plans:
        for cost in engine.COST:
            for mode in ("retain", "pay"):
                for i in range(N-11):
                    starts.append(account(spans, plans, key, cost, mode, i, i+12)[0])
    csv_save("Starts.csv", starts)
    files = ["Coverage.json", "Signals.csv", "Targets.csv", "Accounts.csv", "Months.csv",
             "Attribution.csv", "Segments.csv", "Starts.csv", "Freeze.json", "replay.py"]
    json_save("Score.json", dict(inputs=HASHES, outputs={f: sha(HERE/f) for f in files},
                                 engine=engine.__name__, python=sys.version.split()[0], reader=duckdb.__version__,
                                 counts=dict(accounts=len(accounts), starts=len(starts), months=len(months),
                                             segments=len(segments), contributions=len(funds))))
    print("Reconciled", len(accounts), "accounts and", len(starts), "fresh annual starts")


if __name__ == "__main__":
    run()
