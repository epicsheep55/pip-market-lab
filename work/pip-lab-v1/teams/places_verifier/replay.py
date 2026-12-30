"""Independent, offline check of PIP-173 using only the frozen plan and OHLC exports."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "three_places"
EXPECTED = "b77e24a5fe446f04fa0a41beba1391f1912fb0221c21f582e38577bc1267042c"
NAMES = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
BEGIN = date(2019, 11, 1)
END = date(2026, 11, 30)
INTERVALS = {"early": (date(2020, 1, 1), date(2023, 12, 31)),
             "later": (date(2024, 1, 1), END)}
START = 8_000_000
TICKET = 620_000
LIMIT = 820_000
STOP = Q(85, 100)
RULES = ("Keep", "Replace", "Reset", "Hold", "BTC", "Cash")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(name, data):
    (HERE / name).write_text(json.dumps(data, default=str, indent=2) + "\n", encoding="utf-8")


def days(start, end):
    for n in range(1 + (end - start).days):
        yield start + timedelta(days=n)


def price_str(value):
    with localcontext() as ctx:
        ctx.prec = 80
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


@dataclass(frozen=True, slots=True)
class Bar:
    open: Q
    high: Q
    low: Q
    close: Q


def read_panel():
    if digest(SOURCE / "Plan.md") != EXPECTED or json.loads(
        (SOURCE / "Freeze.json").read_text(encoding="utf-8-sig")
    )["sha256"] != EXPECTED:
        raise ValueError("Frozen design could not be verified")
    panel = {day: {} for day in days(BEGIN, END)}
    receipts = {}
    for symbol in NAMES:
        file = SOURCE / "prices" / (symbol + ".csv")
        checksum = digest(file)
        with file.open(newline="", encoding="utf-8-sig") as stream:
            entries = csv.DictReader(stream)
            if entries.fieldnames != ["date", "open", "high", "low", "close"]:
                raise ValueError((symbol, "headers", entries.fieldnames))
            for row in entries:
                stamp = date.fromisoformat(row["date"])
                if stamp not in panel or stamp.isoformat() != row["date"] or symbol in panel[stamp]:
                    raise ValueError((symbol, "unexpected or duplicate date", row["date"]))
                values = [Decimal(row[col]) for col in ("open", "high", "low", "close")]
                if None in row or any(not num.is_finite() or num <= 0 for num in values):
                    raise ValueError((symbol, stamp, "nonpositive price or invalid row"))
                bar = Bar(*map(Q, values))
                if not (bar.low <= bar.open <= bar.high and bar.low <= bar.close <= bar.high):
                    raise ValueError((symbol, stamp, "inconsistent high or low"))
                panel[stamp][symbol] = bar
        gaps = [d for d in panel if symbol not in panel[d]]
        if gaps or digest(file) != checksum:
            raise ValueError((symbol, "missing days or file changed", gaps))
        receipts[file.name] = {"sha256": checksum, "rows": len(panel)}
    return panel, receipts


@dataclass(frozen=True)
class Costs:
    fixed: int
    fraction: Q

    def debit(self, stake):
        return stake + 2 * self.fixed

    def proceeds(self, exact):
        return int(exact * self.fraction**2)


RATES = {"standard": Costs(3100, Q(998, 1000)), "stress": Costs(6200, Q(995, 1000))}


def rank(panel, monday, names):
    recent = panel[monday - timedelta(days=2)]
    prior = panel[monday - timedelta(days=30)]
    scores = {s: recent[s].close / prior[s].close for s in names}
    sequence = sorted(scores, key=lambda s: (-scores[s], s))
    positive = [s for s in sequence if scores[s] > 1]
    choices = positive[:3] if len(positive) * 2 >= len(names) else []
    return positive, choices


def schedules(panel, first, last, names):
    return {day: rank(panel, day, names) for day in days(first, last)
            if day.weekday() == 0 and (last - day).days >= 6}


def blocked(amount, spendable, settled, exempt):
    if amount > spendable:
        return "insufficient_cash"
    if not exempt:
        if amount > LIMIT:
            return "absolute_limit"
        if amount * 10 > settled:
            return "ten_percent"
    return None


@dataclass(frozen=True)
class Lot:
    bought: date
    principal: int
    price: Q
    stop: Q

    def gross(self, price):
        return self.principal * price / self.price


@dataclass(frozen=True)
class Sale:
    name: str
    entry: date
    exit: date
    reason: str
    entry_price: str
    exit_price: str
    principal: int
    debit: int
    gross: int
    credit: int
    fixed: int
    variable: int
    costs: int
    net: int
    elapsed_days: int


class Ledger:
    def __init__(self, costs, rule):
        self.costs = costs
        self.rule = rule
        self.cash = START
        self.realized = 0
        self.live = {}
        self.sales = []
        self.rejections = []
        self.closes = []

    def buy(self, day, name, price):
        assert len(self.live) < 3 and name not in self.live
        single = self.rule == "BTC"
        principal = TICKET * (3 if single else 1)
        debit = self.costs.debit(principal)
        denial = blocked(debit, self.cash, START + self.realized, single)
        if denial:
            self.rejections.append((day, name, denial, self.cash, START + self.realized, debit))
            return
        self.cash -= debit
        self.live[name] = Lot(day, principal, price, price * STOP)

    def sell(self, day, name, price, reason):
        position = self.live.pop(name)
        exact = position.gross(price)
        gross = int(exact)
        credit = self.costs.proceeds(exact)
        debit = self.costs.debit(position.principal)
        variable = gross - credit
        fixed = debit - position.principal
        net = credit - debit
        assert net == gross - position.principal - fixed - variable
        self.cash += credit
        self.realized += net
        self.sales.append(Sale(name, position.bought, day, reason, price_str(position.price),
                               price_str(price), position.principal, debit, gross, credit, fixed,
                               variable, fixed + variable, net, (day - position.bought).days))

    def record(self, day, bars):
        inventory_cost = sum(self.costs.debit(p.principal) for p in self.live.values())
        assert 0 <= self.cash == START + self.realized - inventory_cost
        inventory_value = sum(self.costs.proceeds(p.gross(bars[s].close))
                              for s, p in self.live.items())
        self.closes.append((day, self.cash + inventory_value, self.cash, len(self.live)))

    def next_day(self, day, bars, rank_info, start_buy, last_day):
        if self.rule in ("Keep", "Replace", "Reset"):
            opening_stops = {s for s, p in self.live.items() if bars[s].open <= p.stop}
            for name in sorted(opening_stops):
                self.sell(day, name, bars[name].open, "opening_stop")
            if rank_info is not None:
                positive, choices = rank_info
                retention = {"Keep": 5, "Replace": 3, "Reset": 0}[self.rule]
                weekly_sales = set(self.live).difference(positive[:retention])
                for name in sorted(weekly_sales):
                    self.sell(day, name, bars[name].open, "reset" if not retention else "rank")
                unavailable = opening_stops | set(self.live)
                if self.rule != "Reset":
                    unavailable |= weekly_sales
                for name in choices:
                    if len(self.live) == 3:
                        break
                    if name not in unavailable:
                        self.buy(day, name, bars[name].open)
            for name in sorted(self.live):
                threshold = self.live[name].stop
                if bars[name].low <= threshold:
                    self.sell(day, name, threshold, "low_stop")
        elif start_buy:
            for name in {"BTC": ["BTC"], "Hold": ["BTC", "ETH", "BNB"], "Cash": []}[self.rule]:
                self.buy(day, name, bars[name].open)
        if last_day:
            for name in sorted(self.live):
                self.sell(day, name, bars[name].close, "final")
        self.record(day, bars)


def replay(panel, schedule, first, last, costs, rule):
    book = Ledger(costs, rule)
    first_monday = min(schedule)
    for day in days(first, last):
        book.next_day(day, panel[day], schedule.get(day), day == first_monday, day == last)
    assert not book.live
    assert book.cash - START == sum(s.net for s in book.sales) == book.realized
    return book


def drawdowns(closes):
    peak, started = START, "initial"
    worst_delta = worst_ratio = (0, Q(0), START, "initial", None, START)
    for stamp, balance, *_ in closes:
        if balance >= peak:
            peak, started = balance, stamp
        decline = (peak - balance, Q(peak - balance, peak), peak, started, stamp, balance)
        if decline[0] > worst_delta[0]:
            worst_delta = decline
        if decline[1] > worst_ratio[1]:
            worst_ratio = decline

    def describe(event):
        amount, ratio, high, start, low_day, low = event
        recovery = next((d for d, b, *_ in closes if low_day and d > low_day and b >= high), None)
        return {"loss": amount, "percentage": float(100 * ratio), "peak": high, "peak_day": start,
                "trough": low, "trough_day": low_day, "recovery": recovery}
    return {"by_amount": describe(worst_delta), "by_percent": describe(worst_ratio)}


def summarize(book, schedule):
    rows = book.sales
    top = max(rows, key=lambda x: x.net, default=None)
    total_debit = sum(s.debit for s in rows)
    total_credit = sum(s.credit for s in rows)
    principal = sum(s.principal for s in rows)
    gross = sum(s.gross for s in rows)
    charges = sum(s.costs for s in rows)
    assert book.cash == START + gross - principal - charges == START + total_credit - total_debit
    annual = {}
    for yr in sorted({d.year for d, *_ in book.closes}):
        group = [s for s in rows if s.exit.year == yr]
        annual[yr] = {"net": sum(s.net for s in group), "sales": len(group)}
    best_year = max(annual, key=lambda y: annual[y]["net"])
    dropped_year = max(0, annual[best_year]["net"])
    dropped_sale = max(0, top.net) if top else 0
    return {
        "ending_cash": book.cash, "net": book.realized, "sales": len(rows), "open": len(book.live),
        "missing_exits": 0, "rejected": len(book.rejections),
        "rejection_reasons": Counter(row[2] for row in book.rejections),
        "principal": principal, "debits": total_debit, "gross_proceeds": gross,
        "sale_credits": total_credit, "gross_change": gross - principal, "costs": charges,
        "fixed_costs": sum(s.fixed for s in rows), "variable_costs": sum(s.variable for s in rows),
        "wins": sum(s.net > 0 for s in rows), "losses": sum(s.net < 0 for s in rows),
        "flat": sum(s.net == 0 for s in rows), "exit_types": Counter(s.reason for s in rows),
        "unique_entry_days": len({s.entry for s in rows}),
        "holding_days_median": median([s.elapsed_days for s in rows]) if rows else None,
        "holding_days_max": max((s.elapsed_days for s in rows), default=None),
        "active_mondays": len(schedule), "eligible_breadth_mondays": sum(bool(b) for a, b in schedule.values()),
        "balance_days": len(book.closes), "days_by_lots_at_close": Counter(n for _, _, _, n in book.closes),
        "lowest_cash_at_close": min(cash for _, _, cash, _ in book.closes),
        "peak_equity": max(START, max(equity for _, equity, _, _ in book.closes)),
        "lowest_equity": min(START, min(equity for _, equity, _, _ in book.closes)),
        "drawdown": drawdowns(book.closes),
        "biggest_sale": asdict(top) if top else None,
        "without_best_sale_net": book.realized - dropped_sale,
        "without_best_sale_cash": book.cash - dropped_sale,
        "annual": annual, "best_winning_year": best_year if dropped_year else None,
        "without_best_year_net": book.realized - dropped_year,
        "without_best_year_cash": book.cash - dropped_year,
        "net_by_name": {s: sum(t.net for t in rows if t.name == s) for s in sorted({t.name for t in rows})},
    }


def run(panel):
    all_runs = {}
    labels = ["period", "cost", "rule", "excluded"]
    with ((HERE / "Sales.csv").open("w", newline="", encoding="utf-8") as sales,
          (HERE / "Rejected.csv").open("w", newline="", encoding="utf-8") as rejected,
          (HERE / "Closes.csv").open("w", newline="", encoding="utf-8") as closes):
        out = csv.writer(sales)
        out.writerow(labels + ["sequence"] + list(Sale.__dataclass_fields__))
        denials = csv.writer(rejected)
        denials.writerow(labels + ["day", "name", "reason", "cash", "settled", "debit"])
        daily = csv.writer(closes)
        daily.writerow(labels + ["day", "equity", "cash", "lots"])
        for period, (first, last) in INTERVALS.items():
            all_runs[period] = {tier: {} for tier in RATES}
            for removed in ("", *NAMES):
                symbols = [s for s in NAMES if s != removed]
                schedule = schedules(panel, first, last, symbols)
                for tier, costs in RATES.items():
                    for rule in (("Keep",) if removed else RULES):
                        key = (period, tier, rule, removed)
                        book = replay(panel, schedule, first, last, costs, rule)
                        report = summarize(book, schedule)
                        all_runs[period][tier][rule + ("-" + removed if removed else "")] = report
                        out.writerows([*key, index, *asdict(sale).values()]
                                      for index, sale in enumerate(book.sales, 1))
                        denials.writerows([*key, *row] for row in book.rejections)
                        if not removed:
                            daily.writerows([*key, *row] for row in book.closes)
                            print(*key, report["sales"], report["net"], report["costs"],
                                  report["rejected"], report["without_best_sale_net"],
                                  report["without_best_year_net"], flush=True)
    write_json("Summary.json", all_runs)
    return all_runs


def main():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12")
    try:
        panel, files = read_panel()
    except Exception as err:
        write_json("Gap-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json",
                   {"failure": str(err), "simulation": "not started"})
        raise
    runs = run(panel)
    summary = [stats for tiers in runs.values() for variants in tiers.values() for stats in variants.values()]
    local = ["Scope.md", "replay.py", "test_replay.py", "Sales.csv", "Rejected.csv", "Closes.csv", "Summary.json"]
    write_json("Receipt.json", {
        "generated_utc": datetime.now(timezone.utc), "python": sys.version.split()[0],
        "plan_sha256": EXPECTED, "date_range_utc": [BEGIN, END], "input": files,
        "output_and_code_sha256": {f: digest(HERE / f) for f in local if (HERE / f).exists()},
        "cases": len(summary), "sales_rows_including_controls_and_exclusions": sum(s["sales"] for s in summary),
        "rejected_rows_including_controls_and_exclusions": sum(s["rejected"] for s in summary),
        "unit": "integer microdollars except quoted prices in USD, percentages, dates and counts"})


if __name__ == "__main__":
    main()
