"""PIP-281 reduced turnover. Python 3.12, local inputs only, no imports from prior engines."""
from collections import defaultdict
import csv
from datetime import date, datetime, timezone
from decimal import Decimal as D, getcontext, ROUND_FLOOR
import gzip
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = "teams/creative_contributions/"
PRICE = "multi_asset/Adjusted.csv"
TARGET = "multi_asset/results/Targets.csv"
WEIGHT = "adaptive_panel/Weights.csv"
PINS = {
    "teams/cash_bridge/Plan.md": "4b458585e58d50ec55a586dc47e32f3672514d5ddd9ccd7dcabd3e362d9e3fe1",
    "teams/cash_bridge/partial/Plan.md": "6ed474558b1f53f1bb93323eeef0e4048d8e0c0b8227221ecdc985fc63434cb8",
    PRICE: "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
    TARGET: "41dd998e63966a6ff4919bbc06dafce543c42768fb93787878133347529de6be",
    WEIGHT: "20c9a28ba2f950dec3001db95ec2eb8548713bfcfc64699b00e9df5d82709f37",
    OLD+"Accounts.csv": "c0b2755ae0426b03b4dddb73382b9d86aff01cfe410ed7e7d19dd1093624d268",
    OLD+"Months.csv": "8a861522f455fca40a9963bc19a9b88fb1c915347270c8b423c6e6f811343f6c",
    OLD+"Summary.json": "529f731f177cfc0470cbacec4aedc4fe164a927a62e0ad018c824e149d660e9e",
}
getcontext().prec = 37
ZERO = D(0)
ONE = D(1)
TINY = D("1e-20")
CHECK = D("1e-5")
CENT = D(".01")
START = D(40000)
BILL = D(4000)
RATES = {"standard": D(".0005"), "stress": D(".002")}
METHODS = ("blend", "leader", "spy", "qqq", "cash", "blend_no_spy")
STARTS = tuple(f"{year}-01" for year in range(2017, 2022))
INCOME = (1000, 2000)
KEYS = ("start", "strategy", "cost", "contribution", "policy", "shock", "omit")


def require(condition, *what):
    if not condition:
        raise ValueError(what)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read_json(p):
    return json.loads(p.read_bytes())


def inputs():
    for path, expected in PINS.items():
        require(digest(ROOT / path) == expected, "changed input", path)
    protocol = read_json(HERE / "Protocol.json")
    require(protocol["plan_sha256"] == digest(HERE / "Plan.md"), "bad design")
    prior = read_json(ROOT / OLD / "Summary.json")
    for name in ("Accounts.csv", "Months.csv"):
        require(prior["files"][name] == PINS[OLD + name], "prior archive mismatch", name)
    return {**PINS, **{p.relative_to(ROOT).as_posix(): digest(p)
                       for p in (HERE / "Protocol.json", HERE / "sales.py")}}


def output(name, data):
    p = HERE / name
    require(p.parent == HERE and p.resolve() == p, "output outside study")
    if not p.exists():
        with p.open("xb") as f:
            f.write(data)
    require(p.read_bytes() == data, "existing output differs", name)
    return digest(p)


def tidy(x):
    return round(float(x), 9) if isinstance(x, D) else x


def pack(x):
    return (json.dumps(x, indent=2, sort_keys=True, default=tidy, allow_nan=False)+"\n").encode("ascii")


def csv_bytes(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, rows[0], lineterminator="\n")
    writer.writeheader()
    for row in rows:
        require(rows[0].keys() == row.keys(), "CSV schema changed")
        writer.writerow({k: tidy(v) for k, v in row.items()})
    return buffer.getvalue().encode("ascii")


def read_table(path):
    with (ROOT / path).open(newline="", encoding="ascii") as f:
        yield from csv.DictReader(f)


def archive():
    calendar, weights = defaultdict(list), defaultdict(dict)
    prior = ""
    symbols = set()
    for row in read_table(PRICE):
        d = row.pop("Date")
        require(prior < d and date.fromisoformat(d).isoformat() == d, "dates out of order")
        prior = d
        if not "2017-01" <= d[:7] <= "2026-06":
            continue
        prices = {s: D(v) for s, v in row.items()}
        symbols.update(prices)
        require(set(prices) == symbols and len(symbols) == 24, "instrument gap")
        require(all(x.is_finite() and x > 0 for x in prices.values()), "price gap")
        calendar[d[:7]].append((d, prices))
    require(list(calendar) == [f"{2017+n//12}-{1+n%12:02d}" for n in range(114)], "missing month")
    require(all(len(days) > 15 for days in calendar.values()), "incomplete month")
    for path in (TARGET, WEIGHT):
        for row in read_table(path):
            m, method, sym, fraction = row["month"], row["strategy"], row["symbol"], D(row["weight"])
            if method not in METHODS or m not in calendar:
                continue
            v = weights[method, m]
            require(sym not in v and sym in symbols | {"CASH"} and 0 <= fraction <= 1, "invalid target")
            v[sym] = fraction
    for m in calendar:
        for method in METHODS:
            if method == "blend_no_spy":
                weights[method, m] = {s: a for s, a in weights["blend", m].items() if s != "SPY"}
            v = weights[method, m]
            if method == "leader":
                require(abs(sum(v.values()) - 1) < D("1e-12") and "CASH" in v, "leader target gap")
                del v["CASH"]
            elif method in ("blend", "spy", "qqq"):
                require(v, "missing passive or blend weights")
            elif method == "cash":
                require(not v, "cash cannot buy")
            require(sum(v.values()) <= 1 + D("1e-12") and all(val > 0 for val in v.values()), "weight sum")
    return dict(calendar), dict(weights)


def cents(x):
    return max(ZERO, x + TINY).quantize(CENT, rounding=ROUND_FLOOR)


class Book:
    """One investment account. Unreleased household amounts stay outside this book."""
    def __init__(self, cost):
        self.rate = RATES[cost]
        self.cash = START
        self.units = {}
        self.delay = False
        self.reset_month()

    def reset_month(self):
        self.buys = self.sales = self.full_sales = 0
        self.fees = self.turnover = self.net_sales = self.buy_outlay = ZERO

    def invested(self, prices):
        return sum((u * prices[s] for s, u in self.units.items()), ZERO)

    def value(self, prices):
        return self.cash + self.invested(prices) * (1 - self.rate) - len(self.units)

    def normalize_cash(self):
        require(self.cash > -TINY and self.cash.is_finite(), "overdraft", self.cash)
        if abs(self.cash) < TINY:
            self.cash = ZERO

    def sell(self, prices, sym, gross, close):
        require(gross > 0, "empty sale")
        if close:
            require(abs(gross - self.units[sym] * prices[sym]) < TINY, "wrong sale size")
            del self.units[sym]
            self.full_sales += 1
        else:
            self.units[sym] -= gross / prices[sym]
            require(self.units[sym] > 0, "negative or missing holding")
        fee = 1 + self.rate * gross
        self.sales += 1
        self.fees += fee
        self.turnover += gross
        self.net_sales += gross - fee
        self.cash += gross - fee

    def reduce(self, prices, target):
        before = self.cash + self.invested(prices)
        for s in sorted(self.units):
            current = self.units[s] * prices[s]
            excess = current - target.get(s, ZERO) * before
            if s not in target or excess >= 25:
                self.sell(prices, s, excess, s not in target)
        self.normalize_cash()

    def increase(self, prices, target):
        wealth = self.cash + self.invested(prices)
        amounts = {s: wealth * target[s] - self.units.get(s, ZERO) * prices[s] for s in sorted(target)}
        asks = {s: a for s, a in amounts.items() if a >= 25}
        if not asks or self.cash <= len(asks):
            return
        share = min(ONE, (self.cash - len(asks)) / ((1 + self.rate) * sum(asks.values())))
        for s, ask in asks.items():
            gross = ask * share
            fee = 1 + self.rate * gross
            self.cash -= gross + fee
            self.units[s] = self.units.get(s, ZERO) + gross / prices[s]
            self.fees += fee
            self.buys += 1
            self.buy_outlay += gross + fee
            self.turnover += gross
        self.normalize_cash()

    def reserve(self, prices, supplied, target, full):
        """Remove a cent-denominated amount only after reserving the remaining exit charges."""
        cash_before = self.cash
        value_before = self.value(prices)
        gross, name = ZERO, None
        fees_before, sales_before = self.fees, self.sales
        request = min(target, cents(value_before - supplied))
        if full:
            self.reduce(prices, {})
            require(not self.units and abs(self.cash - value_before) < TINY, "full closure")
        elif request > cash_before:
            request = max(cents(cash_before), min(target, cents(value_before - supplied - 1)))
            if request > cash_before + TINY:
                name = min(self.units, key=lambda s: (-(self.units[s] * prices[s]), s))
                gross = (request - cash_before + 1) / (1 - self.rate)
                require(gross < self.units[name] * prices[name], "single sale insufficient")
                self.sell(prices, name, gross, False)
                require(abs(self.cash - request) < TINY, "wrong net amount")
        self.delay = self.sales > sales_before
        self.cash -= request
        self.normalize_cash()
        net = self.value(prices)
        require(abs(value_before - request - int(name is not None) - net) < TINY, "exit fee reservation")
        require(not request or net + TINY >= supplied, "principal used for withdrawal")
        require(ZERO <= request <= target, "reserve cap")
        return dict(allocated=request, cash_before=cash_before, sweep_sales=self.sales - sales_before,
                    sweep_fees=self.fees - fees_before, partial_symbol=name, partial_gross=gross)


def replay(days, weights, labels, cut=()):
    b = Book(labels["cost"])
    contributed = D(labels["contribution"])
    original = labels["policy"] == "original"
    partial = labels["policy"] == "partial"
    require(labels["policy"] in ("original", "bridge", "partial"), "bad policy")
    months = [m for m in days if m >= labels["start"]]
    omit_income = {"steady": (), "first": (61,), "consecutive": (61, 62),
                   "bookends": (61, len(months))}[labels["shock"]]
    require(not original or not omit_income and not cut, "old comparator only")
    principal = previous = START
    wait = carry = external = paid_total = gains = ZERO
    unit = peak = ONE
    drawdown = under = ZERO
    ledger = []
    for n, m in enumerate(months, 1):
        spending = n > 60
        prepay = n == 59 and not original
        income = earned = ZERO if n in omit_income else contributed
        deposit = ZERO if spending else income
        if not spending:
            income = ZERO
        bill = BILL if spending else ZERO
        external += earned
        release = wait
        carry += release
        target = {} if m in cut else weights[labels["strategy"], m]
        clock = days[m]
        b.reset_month()
        for i, (day, prices) in enumerate(clock):
            if i == 0:
                b.reduce(prices, target)
                buy_day = 3 if b.delay or b.sales else 0
                b.delay = False
            if i == buy_day:
                b.increase(prices, target)
            if i == len(clock)-1:
                paid = min(bill, carry + income)
                carry += income - paid
                require(0 <= carry <= BILL and (not original or not carry), "bad household carry")
                paid_total += paid
                need = (BILL - (income if original else carry)) if spending or prepay else ZERO
                require(not prepay or need == BILL, "initial request")
                close_all = n == len(months) or (spending or prepay) and not partial
                sweep = b.reserve(prices, principal, need, close_all)
                wait = sweep["allocated"]
                post = b.value(prices)
                value = post + wait
            else:
                value = b.value(prices)
            require(value > 0 and value.is_finite(), "net daily value")
            today = unit * (value / previous)
            peak = max(peak, today)
            drawdown = max(drawdown, ONE - today / peak)
            under = max(under, principal - value)
        unit = today
        gain = value - previous
        if abs(gain) < TINY:
            gain = ZERO
        gains += gain
        b.cash += deposit
        principal += deposit
        closing = post + deposit
        require(abs(closing - b.value(prices)) < TINY, "closing book")
        require(abs(START + external + gains - closing - carry - wait - paid_total) < TINY, "household")
        require(abs(previous + gain + deposit - closing - wait) < TINY, "investment")
        require((not release or n >= 60) and (not paid or n >= 61), "early payment")
        if n <= 58:
            require(not wait and not carry and not release, "premature separation")
        exposure = b.invested(prices)
        log = dict(**labels, n=n, month=m, omitted=int(m in cut), opening=previous, closing=closing,
                   supplied=principal, gain=gain, earned=earned, deposit=deposit, income=income,
                   released=release, release_day=clock[3][0] if release else None, carry=carry,
                   bill=bill, paid=paid, gap=bill-paid, target_refill=need, **sweep,
                   fees=b.fees, buys=b.buys, sales=b.sales, full_sales=b.full_sales, turnover=b.turnover,
                   purchase_cost=b.buy_outlay, sale_proceeds=b.net_sales, exposure=exposure, invested_cash=b.cash,
                   exit_fees_reserved=exposure * b.rate + len(b.units), open_names=len(b.units),
                   buy_session=buy_day+1 if b.buys else None, drawdown=drawdown, max_below_supplied=under)
        ledger.append(log)
        previous = closing
    require(not b.units and abs(b.cash-previous) < TINY and principal == START+60*contributed, "terminal")
    return ledger


def total(rows, field):
    return sum((r[field] for r in rows), ZERO)


def rolling(rows):
    return [(total(rows[i-11:i+1], "gain"), rows[i-11]["month"], rows[i]["month"])
            for i in range(11, len(rows))]


def earliest_peak(rows):
    return max(rolling(rows), key=lambda t: t[0])


def account(rows):
    last = rows[-1]
    key = {k: last[k] for k in KEYS}
    bills = rows[60:]
    supplied = last["supplied"]
    final = last["closing"]
    gain = total(rows, "gain")
    phase = total(bills, "gain")
    paid, received = total(bills, "paid"), total(bills, "income")
    before = rows[59]["closing"] + rows[59]["carry"] + rows[59]["allocated"]
    idle = last["allocated"] + last["carry"]
    change = final + idle - before
    first_fail = next((r["month"] for r in bills if r["gap"] > 0), None)
    low = min(rows, key=lambda r: r["gain"])
    low_year = min(rolling(rows), key=lambda t: t[0])
    high_year = earliest_peak(rows)
    checks = [final + total(rows, "allocated") - supplied - gain,
              total(rows, "sale_proceeds") - total(rows, "purchase_cost") - gain,
              total(rows, "allocated") - total(rows, "released") - last["allocated"],
              paid + total(bills, "gap") - BILL * len(bills),
              change - phase - received + paid,
              total(rows, "earned") - total(rows, "deposit") - received]
    require(max(map(abs, checks)) < TINY, "account identity", key)
    if key["strategy"] == "cash":
        require(gain == total(rows, "fees") == total(rows, "allocated") == ZERO, "cash earned money")
    if key["policy"] == "partial":
        require(all((r["sweep_sales"] in (0, 1) and bool(r["sweep_sales"]) == bool(r["partial_symbol"]))
                    for r in rows[:-1]), "surplus sales")
    return dict(**key, months=len(rows), spending_months=len(bills), supplied=supplied, earned=total(rows, "earned"),
                final_cash=final, carry=last["carry"], pending=last["allocated"], ending_assets=final+idle,
                initial_reserve=rows[58]["allocated"], switch_assets=before, wealth_change=change,
                old_wealth_spent=min(max(ZERO, paid-received), max(ZERO, -change)),
                ending_principal_gap=max(ZERO, supplied-final), max_below_supplied=last["max_below_supplied"],
                drawdown=last["drawdown"], restocked=int(idle >= BILL), full_bills=sum(not r["gap"] for r in bills),
                first_gap=first_fail, first_bill_paid=bills[0]["paid"], paid=paid, gap=total(bills, "gap"),
                spending_income=received, gain=gain, average_gain=gain/len(rows), spending_gain=phase,
                first_12_gain=total(rows[:12], "gain"), first_16_gain=total(rows[:16], "gain"),
                after_12_gain=total(rows[12:], "gain"), months_4k=sum(r["gain"] >= BILL for r in rows),
                current_funded=sum(r["gain"] + r["income"] >= BILL for r in bills),
                losing_months=sum(r["gain"] < 0 for r in rows),
                spending_losses=sum(r["gain"] < 0 for r in bills),
                worst_month=low["month"], worst_gain=low["gain"], worst_year_start=low_year[1],
                worst_year_end=low_year[2], worst_year=low_year[0], best_year=high_year[0],
                allocated=total(rows, "allocated"), released=total(rows, "released"),
                buys=int(total(rows, "buys")), sales=int(total(rows, "sales")), full_sales=int(total(rows, "full_sales")),
                partial_tickets=sum(bool(r["partial_symbol"]) for r in rows),
                partial_under_25=sum(0 < r["partial_gross"] < 25 for r in rows),
                cash_only_sweeps=sum(bool(r["allocated"]) and not r["sweep_sales"] for r in rows[:-1]),
                turnover=total(rows, "turnover"), fees=total(rows, "fees"),
                cost_of_buys=total(rows, "purchase_cost"), proceeds=total(rows, "sale_proceeds"))


def compare_archive(rebuilt):
    def old_key(row):
        return row["start"], row["strategy"], row["cost"], int(row["contribution"])

    def differences(old, new, fields):
        for left, right in fields.items():
            delta = abs(D(old[left])-new[right])
            require(delta < CHECK, "prior discrepancy", old_key(old), old.get("month"), left, delta)
            yield delta
    common = ("opening", "closing", "gain", "supplied", "earned", "deposit", "allocated", "released",
              "fees", "turnover", "buys", "sales", "full_sales", "drawdown")
    fields = {k: k for k in common} | {"gap_available": "gap", "external_spent": "income"}
    errors = []
    traces = {k: v for k, v in rebuilt.items() if k[1] != "blend_no_spy"}
    seen = set()
    for row in read_table(OLD+"Months.csv"):
        k = old_key(row)
        if row["mode"] != "hybrid" or k not in traces:
            continue
        n = int(row["n"])
        r = traces[k][n-1]
        require((k, n) not in seen and row["month"] == r["month"], "prior date")
        require(row["release_day"] == (r["release_day"] or ""), "prior release")
        seen.add((k, n))
        errors.extend(differences(row, r, fields))
    require(len(seen) == sum(map(len, traces.values())) == 3600, "prior month count")
    closed = set()
    common = ("gain", "fees", "turnover", "final_cash", "sales", "buys", "full_sales",
              "first_12_gain", "first_16_gain", "after_12_gain", "allocated", "released", "pending")
    prior_fields = {k: k for k in common} | {"available_shortfall": "gap", "spending_phase_gain": "spending_gain"}
    for row in read_table(OLD+"Accounts.csv"):
        k = old_key(row)
        if row["mode"] != "hybrid" or k not in traces:
            continue
        require(k not in closed, "prior duplicate")
        closed.add(k)
        errors.extend(differences(row, account(traces[k]), prior_fields))
    require(len(closed) == len(traces) == 40, "prior account count")
    return dict(prior_accounts=len(closed), prior_months=len(seen), numeric_fields=len(errors),
                maximum_delta=str(max(errors)), release_dates=len(seen))


def test_sweeps():
    tests = 0
    for fee in RATES:
        for cash, surplus, target, expected, ticket in (
            ("0", "0", 4000, "0", False),
            ("0", "-0.02", 4000, "0", False),
            ("0", "0.99", 4000, "0", False),
            ("0", "1.029", 4000, "0.02", True),
            ("0", "3999.8", 4000, "3998.8", True),
            ("4000", "4000", 4000, "4000", False),
            ("3999.75", "4000.5", 4000, "3999.75", False),
            ("3999.75", "4001", 4000, "4000", True),
            ("200.01", "200.009", 4000, "200", False),
            ("0.32", "10000", 0, "0", False)):
            b = Book(fee)
            b.cash = D(cash)
            prices = {"B": ONE, "A": ONE}
            wealth = 100000 + D(surplus)
            b.units = dict.fromkeys(prices, (wealth-b.cash+2)/(2*(1-b.rate)))
            result = b.reserve(prices, D(100000), D(target), False)
            require(result["allocated"] == D(expected) and b.delay == ticket, "sweep test", cash, surplus)
            require(result["partial_symbol"] == ("A" if ticket else None), "largest ticker tie break")
            check = b.reserve(prices, D(100000), ZERO, True)
            require(check["sweep_sales"] == 2 and abs(b.cash-wealth+D(expected)+int(ticket)) < TINY,
                    "closure after sweep")
            tests += 1
    return tests


def labels(start, method, fee, income, policy, shock="steady", omit="none"):
    return dict(zip(KEYS, (start, method, fee, income, policy, shock, omit), strict=True))


def schedules():
    for start, method, cost, amount in product(STARTS, METHODS, RATES, INCOME):
        yield start, method, cost, amount, "steady", "none"
        if start in (STARTS[0], STARTS[-1]):
            for shock in ("first", "consecutive", "bookends"):
                yield start, method, cost, amount, shock, "none"
        if start == STARTS[0]:
            for omission in ("best", "saving", "spending"):
                yield start, method, cost, amount, "steady", omission


def compare_pair(full, partial):
    keys = {k: full[k] for k in KEYS if k != "policy"}
    require(all(partial[k] == v for k, v in keys.items()), "wrong match")
    savings = full["fees"] - partial["fees"]
    gain_diff = partial["gain"] - full["gain"]
    bills_diff = partial["paid"] - full["paid"]
    assets_diff = partial["ending_assets"] - full["ending_assets"]
    require(abs(gain_diff - bills_diff - assets_diff) < TINY, "paired reconciliation")
    return dict(**keys, fees_saved=savings, turnover_reduction=full["turnover"]-partial["turnover"],
                net_gain_difference=gain_diff, gross_gain_difference=gain_diff-savings,
                change_in_bills_paid=bills_diff, full_count=full["full_bills"], partial_count=partial["full_bills"],
                full_gap=full["gap"], partial_gap=partial["gap"], ending_asset_difference=assets_diff,
                full_drawdown=full["drawdown"], partial_drawdown=partial["drawdown"],
                full_loss=full["worst_year"], partial_loss=partial["worst_year"])


def run():
    seal = read_json(HERE / "Seal.json")
    require(seal["inputs"] == inputs(), "study changed")
    checks = test_sweeps()
    days, weights = archive()
    baselines = {}
    for spec in product((STARTS[0], STARTS[-1]), METHODS, RATES, INCOME):
        baselines[spec] = replay(days, weights, labels(*spec, "original"))
    prior = compare_archive(baselines)
    windows = {}
    records = []
    for name, income in product(METHODS, INCOME):
        base = baselines[STARTS[0], name, "standard", income]
        for omit, rows in (("best", base), ("saving", base[:60]), ("spending", base[60:])):
            peak, first, last = earliest_peak(rows)
            cut = tuple(m for m in days if first <= m <= last)
            require(len(cut) == 12, "omission length")
            windows[name, income, omit] = cut
            records.append(dict(strategy=name, contribution=income, omit=omit, start=first, end=last, gain=peak))
    accounts, months, pairs = [], [], []
    for start, name, fee, amount, shock, omit in schedules():
        cut = windows.get((name, amount, omit), ())
        paths = []
        for policy in ("bridge", "partial"):
            key = labels(start, name, fee, amount, policy, shock, omit)
            case = replay(days, weights, key, cut)
            paths.append(case)
            accounts.append(account(case))
            months.extend(case)
        for a, b in zip(paths[0][:58], paths[1][:58], strict=True):
            require(all(a[k] == b[k] for k in a if k != "policy"), "premature divergence")
        pairs.append(compare_pair(*accounts[-2:]))
    require(len(accounts) == 672 and len(pairs) == 336 and len(months) == 63936, "study dimensions",
            len(accounts), len(pairs), len(months))
    require(len({tuple(r[k] for k in KEYS) for r in accounts}) == len(accounts), "duplicate")
    focus = [a for a in accounts if a["start"] == STARTS[0] and a["shock"] == "steady"
             and a["omit"] == "none" and a["cost"] == "standard"]
    partial = [a for a in accounts if a["policy"] == "partial"]
    market = [p for p in pairs if p["strategy"] != "cash"]
    files = {}
    for name, rows in (("Accounts.csv", accounts), ("Pairs.csv", pairs), ("Windows.csv", records),
                       ("Prior.csv", [account(r) for r in baselines.values()])):
        files[name] = output(name, csv_bytes(rows))
    files["Months.csv.gz"] = output("Months.csv.gz", gzip.compress(csv_bytes(months), compresslevel=6, mtime=0))
    files["Example.csv"] = output("Example.csv", csv_bytes([r for r in months if r["start"] == STARTS[0]
                                     and r["strategy"] == "blend" and r["cost"] == "standard"
                                     and r["shock"] == "steady" and r["omit"] == "none"]))
    summary = dict(task="PIP-281 partial", status="retrospective shared data and hypothetical fills only",
                   protocol=digest(HERE/"Protocol.json"), seal=digest(HERE/"Seal.json"), files=files,
                   prior=prior, synthetic_sweeps=checks, paired_cases=len(pairs), scenarios=len(accounts),
                   original_paths=len(baselines), months=len(months), distinct_months=len(days),
                   partial_excluded=["2026-07"], sessions=sum(len(s) for s in days.values()),
                   priced_symbols=len(next(iter(days.values()))[0][1]), missing_prices=0, real_trades=0,
                   earliest_session=days["2017-01"][0][0], last_session=days["2026-06"][-1][0],
                   partial_tickets=sum(a["partial_tickets"] for a in partial),
                   partial_below_25=sum(a["partial_under_25"] for a in partial),
                   paid_from_cash_no_trade=sum(a["cash_only_sweeps"] for a in partial),
                   market_pairs=len(market), fees_reduced=sum(p["fees_saved"] > TINY for p in market),
                   lower_net_gain=sum(p["net_gain_difference"] < -TINY for p in market),
                   fewer_bills_funded=sum(p["partial_count"] < p["full_count"] for p in market),
                   more_bills_funded=sum(p["partial_count"] > p["full_count"] for p in market),
                   first_year_48k=sum(a["first_12_gain"] >= 48000 for a in partial),
                   primary=focus)
    print("Summary", output("Summary.json", pack(summary)))
    print("Compared", len(pairs), "pairs over", len(months), "account months", prior)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B required")
    if sys.argv[1:] == ["seal"]:
        require(not (HERE / "Seal.json").exists(), "already sealed")
        print(output("Seal.json", pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=inputs()))))
    else:
        require(not sys.argv[1:], "unsupported arguments")
        run()
