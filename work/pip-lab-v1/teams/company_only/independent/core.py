"""PIP-287 independent dollar accounting. No export of market quotes."""
import csv
import datetime as dt
import hashlib
import io
import itertools
import json
import math
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
TEAMS = HOME.parents[1]
LAB = TEAMS.parent
READER = TEAMS / "company_universe" / "independent"
CHARGES = {"standard": .0005, "stress": .002}
PINS = {
    "teams/company_universe/independent/rebuild.py": "b155f81244a6364a085241f32ebb89c6fff4c5cf3135e0e22a09d7973d4763d6",
    "teams/company_universe/independent/Seal.json": "55d08cfa20844034ace4afe81f315ff46f3b050815e352c87a80c49029f2f221",
    "teams/stock_selection/sizing/Plan.md": "250e2494527b880f03a7865cbd1f61b08840fe3599177ef896df6e644d32cd24",
    "teams/stock_selection/sizing/Paths.csv": "2aa75d87d459e0b7b5db19e2abcb1a0c20bf37b44a039bab6a94a215f90f7a7a",
    "teams/company_only/Plan.md": "170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20",
}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    check(path.resolve() == path and path.is_relative_to(LAB), "unexpected path")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_inputs():
    for k, h in PINS.items():
        check(sha(LAB / k) == h, "changed " + k)
    earlier = json.loads((READER / "Seal.json").read_bytes())["files"]["inputs"]
    for k, h in earlier.items():
        check(sha(LAB / k) == h, "changed " + k)
    return {**earlier, **PINS}


def output(name, data):
    if isinstance(data, list):
        stream = io.StringIO()
        writer = csv.DictWriter(stream, list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
        b = stream.getvalue().encode("ascii")
    else:
        b = (json.dumps(data, allow_nan=False, indent=2, sort_keys=True) + "\n").encode("ascii")
    target = HOME / name
    check(target.parent == HOME and target.resolve() == target, "destination")
    if not target.exists():
        with target.open("xb") as fp:
            fp.write(b)
    check(target.read_bytes() == b, "refusing to change " + name)
    return sha(target)


def prices_and_roster():
    verify_inputs()
    sys.path.insert(0, str(READER))
    import rebuild
    prices, members, coverage = rebuild.load()
    groups = [list(session) for _, session in itertools.groupby(prices, lambda d: d[:7])]
    check(len(groups) == 140 and groups[0] == ["2014-12-31"] and groups[13][0] == "2016-01-04"
          and groups[-2][-1] == "2026-06-30" and groups[-1][-1] == "2026-07-17", "calendar")
    check(sum(len(g) for g in groups[13:-1]) == 2637, "wrong count of complete sessions")
    return prices, members, groups, coverage


def rank(prices, members, lookback):
    eligible = set(members)
    for d in lookback:
        eligible.intersection_update(prices[d])
    start, end = prices[lookback[0]], prices[lookback[-1]]
    return sorted(eligible, key=lambda s: (-end[s] / start[s], s))


def signal_book(prices, members, groups):
    book = {}
    for i, month in enumerate(groups[13:-1]):
        dates = [groups[i][-1], *itertools.chain.from_iterable(groups[i+1:i+13])]
        check(dates[-1] < month[0], "no prior cutoff")
        book[month[0][:7]] = (dates, rank(prices, members, dates))
    return book


class Ledger:
    """Dollar claims accrue the daily gross return. All orders are committed before the next price."""

    def __init__(self, level, opening=40000.):
        self.rate = CHARGES[level]
        self.level = level
        self.start = self.money = self.peak = self.last = float(opening)
        self.risk = 0.
        self.hold = {}
        self.rows = []
        self.trades = []
        self.peak_day = self.dip_day = self.high_day = "opening"
        self.largest = 0.
        self.large_name = self.large_day = ""
        self.reset_counts()

    def reset_counts(self):
        self.purchases = self.sales = self.closures = 0
        self.small_sales = self.small_buys = self.unfunded = self.scaled = 0
        self.charges = self.turnover = 0.

    def reserve(self):
        return len(self.hold) + self.rate * math.fsum(self.hold.values())

    def gross(self):
        return self.money + math.fsum(self.hold.values())

    def sell_plan(self, weights):
        total = self.gross()
        submitted = {}
        for name, value in self.hold.items():
            target = total * weights.get(name, 0.)
            if target == 0:
                submitted[name] = 1.
            elif value - target >= 25.:
                submitted[name] = (value - target) / value
            elif value - target > 1.e-6:
                self.small_sales += 1
        return submitted

    def buy_plan(self, weights):
        total = self.gross()
        needs = {}
        for name, weight in weights.items():
            extra = total * weight - self.hold.get(name, 0.)
            if extra >= 25.:
                needs[name] = extra
            elif extra > 1.e-6:
                self.small_buys += 1
        if not needs:
            return {}
        if self.money <= len(needs):
            self.unfunded += len(needs)
            return {}
        net = (self.money - len(needs)) / (1. + self.rate)
        factor = min(1., net / math.fsum(needs.values()))
        if factor < 1.:
            self.scaled += len(needs)
        return {s: d*factor for s, d in needs.items()}

    def record(self, date, name, amount, side):
        fee = 1. + self.rate * amount
        self.charges += fee
        self.turnover += amount
        self.trades.append((date, name, amount, side))
        self.money += (-amount if side == "buy" else amount) - fee

    def sell(self, d, fractions):
        for name, part in fractions.items():
            check(0. < part <= 1., "sale fraction")
            gross = self.hold[name] * part
            self.record(d, name, gross, "sell")
            self.sales += 1
            if part == 1.:
                self.closures += 1
                self.hold.pop(name)
            else:
                self.hold[name] -= gross
        check(self.money >= -1.e-6, "sale debt")

    def buy(self, d, dollars, today):
        for name, gross in dollars.items():
            check(today[name] > 0. and gross > 0., "unpriced purchase")
            self.record(d, name, gross, "buy")
            self.purchases += 1
            self.hold[name] = self.hold.get(name, 0.) + gross
        check(self.money >= -1.e-6, "purchase debt")
        self.money = max(0., self.money)

    def period(self, days, prices, previous, weights, exit_all=False):
        self.reset_counts()
        orders = orders_buy = {}
        if weights is not None:
            check(all(x > 0 for x in weights.values()) and math.fsum(weights.values()) <= 1. + 1.e-12, "budget")
            orders = self.sell_plan(weights)
            if not orders:
                orders_buy = self.buy_plan(weights)
        prior = prices[previous]
        low = math.inf
        high = -math.inf
        concentration = 0.
        for i, date in enumerate(days):
            today = prices[date]
            for name in self.hold:
                factor = today[name] / prior[name]
                check(math.isfinite(factor) and factor > 0., "missing holding")
                self.hold[name] *= factor
            prior = today
            if i == 0:
                self.sell(date, orders)
                self.buy(date, orders_buy, today)
            if i == 2 and orders:
                orders_buy = self.buy_plan(weights)
            if i == 3 and orders:
                self.buy(date, orders_buy, today)
            marked = self.gross()
            value = marked - self.reserve()
            if self.hold:
                symbol = max(self.hold, key=self.hold.get)
                weight = self.hold[symbol] / marked
                concentration = max(concentration, weight)
                if weight > self.largest:
                    self.largest, self.large_name, self.large_day = weight, symbol, date
            if value > self.peak:
                self.peak = value
                self.high_day = date
            drop = (self.peak - value) / self.peak
            if drop > self.risk:
                self.risk, self.peak_day, self.dip_day = drop, self.high_day, date
            low = min(low, value)
            high = max(high, value)
        if exit_all:
            self.sell(days[-1], {s: 1. for s in self.hold})
            check(not self.hold and abs(self.money-value) < 1.e-5, "reserved exit")
        tracking = dict(month=days[0][:7], opening=self.last, closing=value, net=value-self.last,
                        daily_min=low, daily_max=high, fees=self.charges, turnover=self.turnover,
                        buys=self.purchases, sales=self.sales, closures=self.closures, drawdown=self.risk,
                        small_buys=self.small_buys, small_sales=self.small_sales, unfunded=self.unfunded,
                        scaled=self.scaled, max_weight=concentration)
        self.rows.append(tracking)
        self.last = value

    def account(self):
        check(not self.hold and abs(self.money - self.start - math.fsum(r["net"] for r in self.rows)) < 1.e-5,
              "path not closed")
        fields = ("fees", "turnover", "buys", "sales", "closures", "small_buys", "small_sales", "unfunded", "scaled")
        totals = {f: sum(x[f] for x in self.rows) for f in fields}
        weak = min(self.rows, key=lambda r: r["net"])
        return dict(cost=self.level, start=self.rows[0]["month"], end=self.rows[-1]["month"], months=len(self.rows),
                    cash=self.money, net=self.money-self.start, drawdown=self.risk, **totals,
                    loss_months=sum(r["net"] < 0 for r in self.rows), goal_months=sum(r["net"] >= 4000 for r in self.rows),
                    worst=weak["net"], worst_month=weak["month"], peak=self.peak_day, trough=self.dip_day,
                    max_weight=self.largest, largest=self.large_name, largest_day=self.large_day)
