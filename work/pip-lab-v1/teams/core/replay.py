"""Causal hourly replay. Indices count UTC hours from the start of the archive."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, UTC
from fractions import Fraction

from data import hourly
from ledger import (Credit, DOLLAR, MINIMUM, PRICE, WEEK, POLICIES, Settings,
                    growth_cap, offer, require)

ETH = "ETHUSDT"


def index(day):
    return (int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()) - hourly.START) // 3600


def timestamp(i):
    return datetime.fromtimestamp(hourly.START + 3600*i, UTC).strftime("%Y-%m-%dT%H:00Z")


@dataclass
class Prices:
    opens: dict
    closes: dict

    @classmethod
    def validated(cls):
        panel = hourly.load()
        return cls({s: [round(b.open*PRICE) for b in bars] for s, bars in panel.items()},
                   {s: [round(b.close*PRICE) for b in bars] for s, bars in panel.items()})

    def signal(self, i):
        require(i > 4 * WEEK, "insufficient lookback")
        prior = self.closes
        scores = {s: Fraction(prior[s][i-1], prior[s][i-1-WEEK])
                  for s in sorted(prior) if s != ETH}
        best = max(scores, key=scores.get)
        return (best if scores[best] > 1 else None,
                prior[ETH][i-1] > prior[ETH][i-1-4*WEEK])

    def shadow(self, decision, settings):
        """Run only after a week is complete. No proceeds are credited to the account."""
        name, _ = self.signal(decision)
        if not name:
            return 0
        start = decision + settings.delay
        lot = offer(name, start, self.opens[name][start], 8 * DOLLAR, settings)
        if lot is None:
            return None
        for j in range(start, start + 120):
            if 100 * self.closes[name][j] <= 85 * lot.price:
                lot.schedule(j + 1 + settings.delay, "stop")
                break
        sale = self.opens[name][lot.due]
        if lot.gross(sale) < MINIMUM:
            return None
        return lot.mark(sale, settings) - lot.debit


class Book:
    def __init__(self, policy, initial, settings, trace=None):
        self.name, self.rule = policy, POLICIES[policy]
        self.initial, self.settings = initial, settings
        self.trace = trace
        self.records, self.blocked = Counter(), Counter()
        self.lots = {}
        self.active = not self.rule.cash
        self.frozen = False
        self.g = growth_cap(initial, self.rule.threshold) if self.active else 0
        self.initial_g = self.g
        self.c = self.principal = self.sealed = self.quarantine = 0
        self.deposit(initial - self.g)
        self.gpeak = self.g
        self.peak = initial
        self.maxdd = 0
        self.max_miss = self.pending = self.gpnl = self.fees = 0
        self.ledger = Credit()
        self.sweeps = 0
        self.last = self.mid = initial
        self.first_halt = self.first_floor = None
        self.peak_g_budget = self.budget()

    def deposit(self, amount):
        tradable = amount // 4 if self.rule.traded else 0
        self.principal += tradable
        self.c += tradable
        self.sealed += amount - tradable

    @property
    def cash(self):
        return self.g + self.c + self.sealed + self.quarantine

    def log(self, i, kind, **details):
        if self.trace is not None:
            self.trace.append(dict(time=timestamp(i), event=kind, **details))

    def fail(self, i, reason):
        if not self.active:
            return
        self.active = False
        self.pending = 0
        self.ledger.fail(i)
        if self.first_halt is None:
            self.first_halt = i
        self.records["failures"] += 1
        self.log(i, "growth_halt", cause=reason, baseline=self.ledger.baseline)
        if "g" in self.lots:
            self.lots["g"].schedule(i + self.settings.delay, "growth_halt")
        self.seal_residual(i)

    def seal_residual(self, i):
        if not self.active and "g" not in self.lots and self.g:
            self.log(i, "quarantine", amount=self.g)
            self.quarantine += self.g
            self.g = 0

    def settle(self, i):
        self.seal_residual(i)
        if self.lots:
            return
        if self.pending and self.active and self.rule.threshold:
            extra = self.g - growth_cap(self.cash, self.rule.threshold)
            sweep = max(0, min(self.pending, extra))
            if sweep:
                self.g -= sweep
                self.gpeak -= sweep
                self.deposit(sweep)
                self.sweeps += sweep
                self.records["sweeps"] += 1
                self.log(i, "sweep", amount=sweep, g=self.g, c=self.c, sealed=self.sealed)
        self.pending = 0
        self.peak_g_budget = max(self.peak_g_budget, self.budget())
        self.verify()

    def budget(self):
        if self.rule.legacy:
            return min(self.g, 820_000, self.cash // 10)
        # A Core drawdown can lower the ceiling without generating a Growth
        # profit. Retain the excess in Growth as idle cash, never sweep basis.
        return min(self.g, growth_cap(self.cash, self.rule.threshold))

    def verify(self):
        require(min(self.g, self.c, self.sealed, self.quarantine) >= 0, "negative cash")
        require(self.cash + sum(l.debit for l in self.lots.values()) ==
                self.initial + self.ledger.net + self.gpnl, "equity did not reconcile")
        require(self.c + sum(l.debit for k, l in self.lots.items() if k == "c")
                == self.principal + self.ledger.net - self.ledger.spent, "Core ledger mismatch")
        require(self.sealed + self.principal == self.initial - self.initial_g + self.sweeps,
                "reserve reused")

    def mark(self, i, tape, bar, check_stops=False):
        total = self.cash
        growth = self.g
        for sleeve, lot in self.lots.items():
            price = tape[lot.name][bar]
            value = lot.mark(price, self.settings)
            if sleeve == "g":
                growth += value
            total += value
            if check_stops and 100 * price <= 85 * lot.price:
                lot.schedule(i + self.settings.delay, "stop")
        self.last = total
        self.peak = max(self.peak, total)
        self.maxdd = max(self.maxdd, 1 - total / self.peak)
        if not self.rule.halts:
            return
        self.max_miss = max(self.max_miss, self.peak * 7 // 10 - total)
        if 10 * total <= 7 * self.peak and not self.frozen:
            self.frozen, self.first_floor = True, i
            self.log(i, "portfolio_halt", equity=total, peak=self.peak)
            self.fail(i, "portfolio_floor")
            for lot in self.lots.values():
                lot.schedule(i + self.settings.delay, "portfolio_floor")
        if self.active:
            self.gpeak = max(self.gpeak, growth)
            if 4 * growth <= 3 * self.gpeak:
                self.fail(i, "growth_drawdown")

    def exit_due(self, i, opens):
        ready = [key for key, lot in self.lots.items() if lot.due <= i]
        if not ready:
            return
        # Record same-instant Core settlements before any new Growth failure baseline.
        for sleeve in sorted(ready):
            lot = self.lots[sleeve]
            price = opens[lot.name][i]
            gross = lot.gross(price)
            if gross < MINIMUM:
                self.records["rejected_sale_hours"] += 1
                if not lot.refused:
                    self.records["rejected_sales"] += 1
                    lot.refused = True
                    self.log(i, "sale_blocked", sleeve=sleeve, gross=gross)
                    if sleeve == "g" and self.rule.halts:
                        self.fail(i, "minimum_exit")
                continue
            fee = self.settings.fee(gross)
            proceeds = gross - fee
            self.fees += fee
            pnl = proceeds - lot.debit
            del self.lots[sleeve]
            self.records[sleeve + "_sales"] += 1
            self.records["stop_sales"] += lot.reason == "stop"
            if sleeve == "g":
                self.g += proceeds
                self.gpnl += pnl
                self.pending = max(0, pnl) if self.active else 0
            else:
                self.c += proceeds
                self.ledger.close(pnl, lot.opened, i)
            self.log(i, "sale", sleeve=sleeve, name=lot.name, px=price, gross=gross,
                     fee=fee, pnl=pnl, cause=lot.reason, delayed=lot.refused)
        self.mark(i, opens, i)
        self.settle(i)

    def buy(self, key, lot, i):
        require(key not in self.lots, "duplicate exposure")
        self.lots[key] = lot
        if key == "g":
            self.g -= lot.debit
        else:
            self.c -= lot.debit
        self.fees += lot.fee
        self.log(i, "buy", sleeve=key, name=lot.name, debit=lot.debit,
                 fee=lot.fee, px=lot.price, units=lot.units)

    def enter(self, i, opens, signal, shadow):
        if self.rule.cash or self.frozen or self.lots:
            return
        name, eth = signal
        decision = i - self.settings.delay
        if name:
            price = opens[name][i]
            if self.active:
                budget = self.budget()
                lot = offer(name, i, price, budget, self.settings)
                if lot is not None:
                    self.buy("g", lot, i)
                else:
                    self.records["g_entry_blocked"] += 1
                    if self.rule.halts:
                        self.fail(i, "minimum_entry")
            elif self.ledger.failed is not None:
                excess = self.c - self.principal
                cap = growth_cap(self.cash, self.rule.threshold)
                seed, reason = self.ledger.quote(decision, shadow, excess, cap)
                lot = offer(name, i, price, seed, self.settings) if seed else None
                if lot is not None:
                    eligible = self.ledger.available(excess)
                    since = self.ledger.since
                    self.ledger.commit(seed, decision, shadow, excess, cap)
                    self.c -= seed
                    self.g = self.gpeak = seed
                    self.active = True
                    self.records["restarts"] += 1
                    self.log(i, "restart", amount=seed, excess=excess,
                             baseline=self.ledger.baseline, realized=self.ledger.net,
                             since=since, eligible=eligible, peak=self.peak,
                             shadow=[[timestamp(t), change] for t, change in shadow[-4:]])
                    self.buy("g", lot, i)
                else:
                    self.blocked["minimum" if reason == "qualified" else reason] += 1
        if eth and self.rule.traded and self.c:
            lot = offer(ETH, i, opens[ETH][i], self.c, self.settings)
            if lot is not None:
                self.buy("c", lot, i)
            else:
                self.records["c_entry_blocked"] += 1
        self.verify()
        self.mark(i, opens, i)

    def result(self):
        self.verify()
        rec = self.records
        return dict(policy=self.name, start=self.initial, initial_growth=self.initial_g,
                    peak_growth_budget=self.peak_g_budget, halfway=self.mid, final_mark=self.last,
                    cash=self.cash, unsettled_mark=self.last - self.cash,
                    open_lots=len(self.lots), g_cash=self.g, core_risk_cash=self.c,
                    protected=self.sealed, residual=self.quarantine,
                    portfolio_peak=self.peak, max_drawdown_pct=round(100*self.maxdd, 6),
                    floor=self.peak * 7 // 10 if self.rule.halts else None,
                    max_floor_miss=self.max_miss if self.rule.halts else None,
                    growth_pnl=self.gpnl, core_pnl=self.ledger.net, fees_paid=self.fees,
                    swept=self.sweeps, sweeps=rec["sweeps"], growth_sales=rec["g_sales"],
                    core_sales=rec["c_sales"], stops=rec["stop_sales"],
                    growth_entry_blocks=rec["g_entry_blocked"], core_entry_blocks=rec["c_entry_blocked"],
                    blocked_sales=rec["rejected_sales"], retry_hours_failed=rec["rejected_sale_hours"],
                    failures=rec["failures"], restarts=rec["restarts"],
                    restart_amount=self.ledger.spent, restart_blocks=dict(self.blocked),
                    first_halt=timestamp(self.first_halt) if self.first_halt is not None else None,
                    permanent_halt=timestamp(self.first_floor) if self.first_floor is not None else None,
                    state=("cash" if self.rule.cash else "frozen" if self.frozen else
                           "halted" if not self.active else "active"))


def run(prices, policy, initial, settings=Settings(), start="2024-08-01", end="2026-08-01", trace=None):
    begin, finish = index(start), index(end)
    require(4*WEEK < begin < finish <= len(prices.opens[ETH]), "invalid window")
    book = Book(policy, initial, settings, trace)
    halfway = (begin + finish) // 2
    history, pending = [], None
    first = begin + (-begin) % WEEK  # July 1, 2024 at midnight UTC is Monday.
    for i in range(begin, finish):
        if i == halfway:
            book.mid = book.last
        if book.lots:
            book.exit_due(i, prices.opens)
        if i >= first and i % WEEK == 0 and i + settings.delay + 120 < finish:
            if i > first:
                history.append((i-WEEK, prices.shadow(i-WEEK, settings)))
            # Outstanding positions prevent a new joint decision this week.
            pending = prices.signal(i) if not book.lots else None
        if pending is not None and i % WEEK == settings.delay:
            book.enter(i, prices.opens, pending, history)
            pending = None
        if book.lots:
            book.mark(i+1, prices.closes, i, check_stops=True)
    return book.result()

