"""PIP-287. Local adjusted history only. Python 3.12 -B -I -S."""
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
LAB = HOME.parents[1]
OUT = HOME / "results"
PRIOR = LAB / "teams/company_universe"
SEAL = HOME / "Seal.json"
COSTS = {"standard": .0005, "stress": .002}
BUDGET = 40000.
EPS = 1.e-6
FLAT = 1.
NAMES = ("GOOGL", "NVDA")
INDICES = [(0, 126), (0, 60), (60, 66), (120, 6)] + [
    (i, n) for n in (12, 16) for i in range(127 - n)]


def need(truth, why):
    if not truth:
        raise ValueError(why)


def sha(file):
    need(file.resolve() == file and file.is_relative_to(LAB), "source")
    return hashlib.sha256(file.read_bytes()).hexdigest()


def save(file, obj):
    need(file.resolve() == file and file.parent in (HOME, OUT), "destination")
    if file.suffix == ".json":
        data = (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
    else:
        buf = io.StringIO()
        out = csv.DictWriter(buf, fieldnames=list(obj[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(obj)
        data = buf.getvalue().encode("ascii")
    if not file.exists():
        with file.open("xb") as stream:
            stream.write(data)
    need(file.read_bytes() == data, "changed record " + file.name)
    return sha(file)


def readcsv(file):
    with file.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def pins():
    fixed = {
        HOME/"Plan.md": "170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20",
        HOME/"Freeze.json": "0985dc2cdde3288a8ae88b3cd47ac9161600082c933bb74e34dd099052f3a9dc",
        PRIOR/"Seal.json": "5c43dc8e65ed1e9ee4a6d6e786c5cd01be800ff21968b2722316f0eb7e67bc65",
        PRIOR/"results/Evidence.json": "933a1f0ecbc072ab9f560785ccf2433adbe13ff4249ed2ede2ee2d5960a570b1",
        HOME.parent/"stock_selection/sizing/Plan.md": "250e2494527b880f03a7865cbd1f61b08840fe3599177ef896df6e644d32cd24",
        LAB/"multi_asset/Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
        LAB/"multi_asset/Portfolio.md": "0401acd757b6bacdb3397cc9e33265fca47e966339f667abc42aac55be3bf1ec",
    }
    sources = json.loads((PRIOR/"Seal.json").read_bytes())["files"]
    for name in ("multi_asset/Daily.parquet", "multi_asset/engine.py", "multi_asset/source.py",
                 "teams/company_universe/study.py", "teams/historical_membership/coverage.py",
                 "teams/historical_membership/Coverage.json"):
        fixed[LAB/name] = sources[name]
    files = json.loads((PRIOR/"results/Evidence.json").read_bytes())["csv_sha256"]
    for name in ("Accounts", "Months", "Signals"):
        fixed[PRIOR/("results/" + name + ".csv")] = files[name]
    for path, expected in fixed.items():
        need(sha(path) == expected, "different input " + path.name)
    fixed[HOME/"study.py"] = sha(HOME/"study.py")
    return {file.relative_to(LAB).as_posix(): digest for file, digest in fixed.items()}


def history():
    # Reuse pinned PIP-257 reader only. Its paths and clocks are already verified.
    spec = importlib.util.spec_from_file_location("previous_reader", PRIOR/"study.py")
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    engine = loader.module("daily_sessions", LAB/"multi_asset/engine.py")
    names, spans, archive = loader.read_history(engine)
    dates = loader.module("sessions", LAB/"multi_asset/source.py").session_set()
    archive["partial_july_sessions"] = sum(date >= "2026-07-01" for date in dates)
    return names, spans, archive


def order(blocks, universe):
    need(len(blocks) == 13, "prior year only")
    firstdate, first = blocks[0][-1]
    lastdate, last = blocks[-1][-1]
    observations = [first] + [panel for block in blocks[1:] for _, panel in block]
    keep = set(universe).intersection(*(p.keys() for p in observations))
    need(firstdate[5:7] == lastdate[5:7] and int(lastdate[:4]) - int(firstdate[:4]) == 1, "prior year")
    return sorted(keep, key=lambda s: (-last[s]/first[s], s)), dict(
        begin=firstdate, signal=lastdate, sessions=len(observations),
        excluded="+".join(sorted(set(universe) - keep)))


def winner_diagnostic(spans, first_eligible):
    first, last = spans[13][0][1], spans[-1][-1][1]
    complete = set(first_eligible).intersection(*(p.keys() for block in spans[13:] for _, p in block))
    return sorted(complete, key=lambda s: (-last[s]/first[s], s))[:3], len(complete)


def make_schedules(names, spans):
    signals, years, best, count = [], {}, [], 0
    choices = {"drift": {}, "resize": {}, "broad": {}, "first": {}, "named": {}, "cash": {}, "qqq": {}}
    # Base selection and the two retrospective challenges occupy separate dictionaries.
    for group in ("all", "no_named", "no_best"):
        if group == "no_best":
            best, count = winner_diagnostic(spans, years[2016])
        drop = {"all": (), "no_named": NAMES, "no_best": best}[group]
        pool = sorted(set(names) - set(drop))
        suffix = "" if group == "all" else "_" + group
        for k in range(13, len(spans), 12):
            day = spans[k][0][0]
            year = int(day[:4])
            ordered, details = order(spans[k-13:k], pool)
            need(details["signal"] < day and day[5:7] == "01" and len(ordered) >= 5, "signal")
            signals.append(dict(year=year, group=group, eligible=len(ordered), top="+".join(ordered[:5]),
                                effective=day, removed="+".join(drop), **details))
            for rule in ("drift", "resize"):
                choices.setdefault(rule+suffix, {})[year] = dict.fromkeys(ordered[:5], .2)
            if group == "all":
                years[year] = ordered
                choices["broad"][year] = dict.fromkeys(sorted(ordered), 1/len(ordered))
                choices["first"][year] = dict.fromkeys(years[2016][:5], .2)
                choices["named"][year] = dict.fromkeys(NAMES, .5)
                choices["cash"][year] = {}
                choices["qqq"][year] = {"QQQ": 1.}
    need(len(signals) == 33 and len(choices) == 11, "fixed schedule")
    known = [r for r in readcsv(PRIOR/"results/Signals.csv") if r["strategy"] == "wide"]
    for now, old in zip(signals[:11], known, strict=True):
        need(now["top"].split("+")[:2] == [old["top"], old["second"]], "prior selection")
        need(all(str(now[k]) == old[k] for k in ("effective", "signal", "sessions", "eligible", "excluded")), "prior dates")
    return choices, signals, dict(best_three=best, full_period_eligible=count)


def check_quotes(symbols, panel, date):
    missing = symbols - panel.keys()
    need(not missing, "missing prices on " + date + " " + "+".join(sorted(missing)))


def probe(names, spans):
    # Remove one prior interior daily observation and one future held observation.
    before = order(spans[:13], names)[0]
    label = before[0]
    disturbed = [list(block) for block in spans[:14]]
    def omit(day, quotes):
        return day, {s: p for s,p in quotes.items() if s != label}
    disturbed[13][5] = omit(*disturbed[13][5])
    need(order(disturbed[:13], names)[0] == before, "future leak")
    try:
        run(disturbed, "drift", {2016: dict.fromkeys(before[:5], .2)}, "standard", 0, 1)
    except ValueError as exc:
        need("missing prices" in str(exc) and label in str(exc), "wrong hold failure")
    else:
        raise ValueError("missing exit allowed")
    disturbed[7][4] = omit(*disturbed[7][4])
    after = order(disturbed[:13], names)[0]
    need(after == before[1:], "prior gap")
    return dict(future_gap_stopped=True, future_gap_changed_rank=False, prior_gap_excluded=label)


class Book:
    """Adjusted units held, cash and unsettled sale receipts in USD."""
    def __init__(self, strategy, cost, capital):
        self.tags = dict(strategy=strategy, cost=cost)
        self.rate = COSTS[cost]
        self.cash = self.last = self.peak = capital
        self.pending = self.dd = 0.
        self.positions, self.open, self.closed = {}, {}, []
        self.peak_date = self.dd_peak = self.dd_date = "opening"
        self.counters = {}

    def gross(self, p):
        return self.cash + self.pending + math.fsum(units*p[s] for s,units in self.positions.items())

    def trade(self, symbol, day, gross, *, buy=False, full=False):
        fee = FLAT + self.rate*gross
        row = self.counters
        need(gross > 0 and math.isfinite(gross), "trade amount")
        row["turnover"] += gross
        row["fees"] += fee
        if buy:
            self.cash -= gross + fee
            row["buys"] += 1
            self.open.setdefault(symbol, dict(**self.tags, ticker=symbol, entered=day, buys=0, sales=0,
                                              spent=0., received=0., fees=0.))
            self.open[symbol]["spent"] += gross + fee
            self.open[symbol]["buys"] += 1
        else:
            self.pending += gross - fee
            row["sales"] += 1
            self.open[symbol]["received"] += gross - fee
            self.open[symbol]["sales"] += 1
        self.open[symbol]["fees"] += fee
        if full:
            row["closures"] += 1
            lot = self.open.pop(symbol)
            lot.update(exited=day, net=lot["received"]-lot["spent"])
            self.closed.append(lot)

    def sale_plan(self, p, targets):
        total = self.gross(p)
        quantities = {}
        for s, units in self.positions.items():
            if s not in targets:
                quantities[s] = units
            else:
                excess = units*p[s] - total*targets[s]
                if excess >= 25.:
                    quantities[s] = excess/p[s]
                elif excess > EPS:
                    self.counters["small_sales"] += 1
        return quantities

    def sell(self, day, prices, quantities):
        for s, units in sorted(quantities.items()):
            need(0 < units <= self.positions[s], "oversale")
            self.positions[s] -= units
            full = self.positions[s] == 0.
            self.trade(s, day, units*prices[s], full=full)
            if full:
                del self.positions[s]
        need(self.cash+self.pending >= -EPS, "sale fees")

    def buy(self, prior, targets, day, prices):
        markday, mark = prior
        need(markday < day, "same-day sizing")
        total = self.gross(mark)
        self.cash += self.pending
        self.pending = 0.
        demands = {}
        for s, weight in targets.items():
            amount = weight*total - self.positions.get(s, 0.)*mark[s]
            if amount >= 25.:
                demands[s] = amount
            elif amount > EPS:
                self.counters["small_buys"] += 1
        if not demands:
            return
        cap = self.cash - FLAT*len(demands)
        if cap <= 0:
            self.counters["unfunded"] += len(demands)
            return
        scale = min(1., cap/((1.+self.rate)*math.fsum(demands.values())))
        for s, ask in sorted(demands.items()):
            gross = ask*scale
            self.counters["scaled"] += int(scale < 1.)
            self.trade(s, day, gross, buy=True)
            self.positions[s] = self.positions.get(s, 0.) + gross/prices[s]
        need(self.cash >= -EPS, "overdraft")
        if abs(self.cash) < 1.e-9:
            self.cash = 0.

    def month(self, prior, block, target, last):
        self.counters = dict(fees=0., turnover=0., buys=0, sales=0, closures=0, scaled=0, small_sales=0,
                             small_buys=0, unfunded=0)
        opening, buys_on, sales = self.last, -1, {}
        max_weight, max_name, max_date = 0., "", ""
        minimum, maximum = float("inf"), 0.
        need(not self.pending and prior[0] < block[0][0] and len(block) >= 4, "calendar")
        if target is not None:
            need(math.fsum(target.values()) <= 1.+1.e-12 and "SPY" not in target, "targets")
            check_quotes(set(target) | self.positions.keys(), prior[1], prior[0])
            sales = self.sale_plan(prior[1], target)
            buys_on = 3 if sales else 0
        for j, (day, p) in enumerate(block):
            if j == 0 and sales:
                check_quotes(sales.keys(), p, day)
                self.sell(day, p, sales)
            if j == buys_on:
                check_quotes(target.keys(), p, day)
                self.buy(block[2] if j else prior, target, day, p)
            if not self.positions.keys() <= p.keys():
                check_quotes(self.positions.keys(), p, day)
            gross_values = {s:q*p[s] for s,q in self.positions.items()}
            total = math.fsum(gross_values.values())
            if gross_values:
                biggest = max(gross_values, key=gross_values.get)
                weight = gross_values[biggest]/(total+self.cash+self.pending)
                if weight > max_weight:
                    max_weight, max_name, max_date = weight, biggest, day
            net = self.cash+self.pending+total*(1.-self.rate)-FLAT*len(gross_values)
            need(net >= 0 and math.isfinite(net), "liquidation")
            if net > self.peak:
                self.peak, self.peak_date = net, day
            drawdown = 1.-net/self.peak
            if drawdown > self.dd:
                self.dd, self.dd_peak, self.dd_date = drawdown, self.peak_date, day
            minimum = min(minimum, net)
            maximum = max(maximum, net)
        if last:
            self.sell(day, p, self.positions.copy())
            need(not self.positions and abs(self.cash+self.pending-net) < EPS, "reserved exits")
            net = self.cash + self.pending
        self.last = net
        return dict(**self.tags, month=day[:7], opening=opening, closing=net, net=net-opening, **self.counters,
                    drawdown=self.dd, max_weight=max_weight, max_name=max_name, max_date=max_date,
                    daily_min=minimum, daily_max=maximum)


def run(spans, strategy, plan, cost, start, months, capital=BUDGET):
    book = Book(strategy, cost, capital)
    ledger = []
    for k in range(start+13, start+13+months):
        month = spans[k][0][0]
        year = int(month[:4])
        reset = k == start + 13 or strategy.startswith("resize") or (
            month[5:7] == "01" and strategy not in ("named", "first", "cash", "qqq"))
        ledger.append(book.month(spans[k-1][-1], spans[k], plan[year] if reset else None, k == start+12+months))
    totals = {s:sum(m[s] for m in ledger) for s in book.counters}
    need(not book.open and not book.positions and len(book.closed) == totals["closures"], "open lots")
    need(abs(math.fsum(m["net"] for m in ledger) - (book.last-capital)) < EPS, "monthly profit")
    need(abs(math.fsum(lot["net"] for lot in book.closed) - (book.last-capital)) < EPS, "holding profit")
    big, worst = max(ledger, key=lambda m:m["max_weight"]), min(ledger, key=lambda m:m["net"])
    account = dict(**book.tags, start=ledger[0]["month"], end=ledger[-1]["month"], months=months,
                   cash=book.last, net=book.last-capital, **totals, loss_months=sum(m["net"]<0 for m in ledger),
                   goal_months=sum(m["net"]>=4000. for m in ledger), drawdown=book.dd,
                   peak_date=book.dd_peak, trough_date=book.dd_date, max_weight=big["max_weight"],
                   max_name=big["max_name"], max_date=big["max_date"], worst_month=worst["month"],
                   worst_net=worst["net"])
    return account, ledger, book.closed


def previous_controls(accounts, months):
    checks = {}
    for fname, data, keys, fields in (
        ("Accounts", accounts, ("strategy", "cost", "start", "months"),
         ("cash", "net", "turnover", "fees", "buys", "sales", "closures", "drawdown", "loss_months", "goal_months")),
        ("Months", months, ("strategy", "cost", "month"),
         ("opening", "closing", "net", "turnover", "fees", "buys", "sales", "closures", "drawdown"))):
        def index(row):
            return tuple(str(row[k]) for k in keys)
        current = {index(row):row for row in data}
        count = 0
        for ref in readcsv(PRIOR/"results"/(fname+".csv")):
            if ref["strategy"] not in ("cash", "qqq") or ref["cost"] not in COSTS or ref["mode"] != "retain":
                continue
            observed = current[index(ref)]
            for fld in fields:
                need(abs(float(ref[fld]) - observed[fld]) < (1.e-8 if fld == "drawdown" else 1.e-5), "control " + fld)
            count += 1
        checks[fname] = count
    need(checks == {"Accounts": 4*118, "Months": 4*126}, "control count")
    return checks


def omit(spans, strategy, path, cost, lots, ending):
    tests = [("slot", [(year, s)]) for year in sorted(path) for s in sorted(path[year])]
    lot = max(lots, key=lambda r:r["net"])
    entered = int(lot["entered"][:4])
    through = int(lot["exited"][:4]) - int(lot["exited"][:7] != "2026-06")
    slots = [(y, lot["ticker"]) for y in range(entered, through+1)]
    need(len(tests)==55 and len(slots) and all(s in path[y] for y,s in slots), "omission span")
    tests.append(("holding", slots))
    for kind, excluded in tests:
        reduced = {y:target.copy() for y,target in path.items()}
        for year, name in excluded:
            del reduced[year][name]
        result = run(spans, strategy, reduced, cost, 0, 126)[0]
        yield dict(**result, removed="+".join(str(y)+":"+s for y,s in excluded), kind=kind,
                   baseline=ending, removed_effect=ending-result["cash"])


def score(digest):
    need(sha(SEAL) == digest and pins() == json.loads(SEAL.read_bytes())["files"], "seal")
    names, spans, archive = history()
    schedules, selections, diagnostic = make_schedules(names, spans)
    omission_tests = probe(names, spans)
    accounts, months, holdings, excluded, small = [], [], [], [], []
    for rule, path in schedules.items():
        for cost in COSTS:
            for start, n in INDICES:
                account, detail, lots = run(spans, rule, path, cost, start, n)
                accounts.append(account)
                if n == 126:
                    months.extend(detail)
                    holdings.extend(lots)
                    if rule in ("drift", "resize"):
                        excluded.extend(omit(spans, rule, path, cost, lots, account["cash"]))
            small_case = run(spans, rule, path, cost, 0, 126, 8.)[0]
            need(small_case["cash"] == 8. and small_case["buys"] == 0, "small account")
            small.append(small_case)
        print("Completed", rule, flush=True)
    checks = previous_controls(accounts, months)
    need(len(accounts) == 5060 and len(months) == 2772 and len(excluded) == 224, "coverage")
    need(pins() == json.loads(SEAL.read_bytes())["files"], "input drift")
    files = dict(Accounts=accounts, Months=months, Holdings=holdings, Omissions=excluded,
                 Signals=selections, Small=small)
    OUT.mkdir(exist_ok=True)
    receipt = dict(seal=digest, archive=archive, retrospective=diagnostic, missing_selected=0,
                   gap_tests=omission_tests, prior_control_matches=checks, prior_signal_matches=11,
                   counts={name:len(rows) for name,rows in files.items()},
                   csv_sha256={name:save(OUT/(name+".csv"),rows) for name,rows in files.items()})
    print(save(OUT/"Evidence.json", receipt), receipt["counts"])


if __name__ == "__main__":
    need(sys.version_info[:2] == (3,12) and sys.flags.no_site and sys.flags.isolated and
         sys.dont_write_bytecode and __debug__, "Python 3.12 -B -I -S")
    if sys.argv[1:] == ["seal"]:
        need(not OUT.exists() and not SEAL.exists(), "already sealed")
        print(save(SEAL, dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), files=pins())))
    elif len(sys.argv)==3 and sys.argv[1]=="score":
        score(sys.argv[2])
    else:
        raise SystemExit("seal, or score plus digest")
