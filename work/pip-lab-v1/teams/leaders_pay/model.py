"""Daily close accounting for the sealed PIP-293 counterfactuals."""
import math

FEES = {"standard": 0.0005, "stress": 0.002}
STRATEGIES = ("drift", "drift_no_best", "qqq", "first", "cash")
POLICIES = ("retain", "soft", "lock", "lock_keep", "float", "eight")
BILL, FLOOR, TRIGGER, EPS = 4000., 80000., 160000., 1e-6


def need(condition, text):
    if not condition:
        raise ValueError(text)


def cents(amount):
    return max(0, math.floor(100*amount + 1e-7))/100


class Decline:
    def __init__(self, initial, date="opening"):
        self.high = initial
        self.high_day = self.top = self.low = date
        self.pct = self.loss = 0.
        self.recovered = ""

    def update(self, day, value):
        if value >= self.high:
            self.high, self.high_day = value, day
            if self.pct and not self.recovered:
                self.recovered = day
        elif (drop := 1-value/self.high) > self.pct:
            self.pct, self.loss = drop, self.high-value
            self.top, self.low, self.recovered = self.high_day, day, ""

    def describe(self, prefix):
        return {prefix + f: getattr(self, f) for f in ("pct", "loss", "top", "low", "recovered")}


def sell_units(held, mark, targets, free, reserve, rate, lock_now):
    if lock_now:
        return held.copy()
    values = {s: mark[s]*q for s, q in held.items()}
    sale = {}
    if targets is not None:
        alloc = max(0., free + math.fsum(values.values()) - reserve)
        for s, amount in values.items():
            extra = amount - alloc*targets.get(s, 0.)
            if s not in targets:
                sale[s] = held[s]
            elif extra >= 25.:
                sale[s] = extra/mark[s]
    short = reserve - free - math.fsum(mark[s]*q*(1-rate)-1 for s,q in sale.items())
    if short > EPS:
        left = {s: (q-sale.get(s, 0.))*mark[s] for s,q in held.items() if q>sale.get(s, 0.)}
        if left:
            fraction = (short + sum(s not in sale for s in left))/((1-rate)*math.fsum(left.values()))
            for s, amount in left.items():
                extra = max(amount*fraction, 0. if s in sale else 25.)
                sale[s] = held[s] if amount-extra <= EPS else sale.get(s,0.) + extra/mark[s]
    return {s:held[s] if (held[s]-q)*mark[s] <= EPS else q for s,q in sale.items()}


def buy_dollars(held, mark, targets, free, reserve, rate):
    if not targets:
        return {}
    available = max(0., free-reserve)
    equity = available + math.fsum(q*mark[s] for s,q in held.items())
    needs = {}
    for s,w in targets.items():
        demand = equity*w - held.get(s,0.)*mark[s]
        if demand >= 25.:
            needs[s] = demand
    if not needs or available <= len(needs):
        return {}
    scale = min(1., (available-len(needs))/((1+rate)*math.fsum(needs.values())))
    return {s:d*scale for s,d in needs.items()}


def payment(request, free, net):
    return cents(min(request, free, net-FLOOR))


class Account:
    def __init__(self, strategy, cost, policy, scenario, start, capital=40000.):
        self.tags = dict(strategy=strategy, cost=cost, policy=policy, scenario=scenario, start=start)
        self.strategy, self.policy, self.scenario = strategy, policy, scenario
        self.rate = FEES[cost]
        self.capital = self.free = self.last = capital
        self.protected = self.pending = self.realized = self.pending_gain = self.paid = 0.
        self.held, self.basis = {}, {}
        self.trades, self.months = [], []
        self.dd, self.total_dd, self.phase_dd = Decline(capital), Decline(capital), None
        self.cross = self.trigger = self.lock_date = ""
        self.trigger_value = self.cross_value = self.trigger_realized = None

    def check_cash(self):
        need(math.isfinite(self.free) and self.free > -EPS, "overdraft")
        if abs(self.free) < 1e-9:
            self.free = 0.

    def sell(self, date, plan, settle, prices, quantities):
        need(plan < date < settle, "sale chronology")
        for s,qty in sorted(quantities.items()):
            need(0 < qty <= self.held[s], "oversold")
            closed = qty == self.held[s]
            gross = qty*prices[s]
            charge = 1 + self.rate*gross
            basis = self.basis[s]*(qty/self.held[s])
            self.basis[s] -= basis
            self.held[s] -= qty
            if closed:
                del self.held[s], self.basis[s]
            self.pending += gross-charge
            gain = gross-charge-basis
            self.realized += gain
            self.pending_gain += gain
            self.trades.append(dict(**self.tags, planned=plan, filled=date, settled=settle, ticker=s,
                                    side="sell", gross=gross, units=qty, fee=charge, basis=basis,
                                    realized=gain, closed=int(closed)))
        need(self.free+self.pending > -EPS, "unfunded sale charges")

    def settle(self, date, new_lock):
        self.free += self.pending
        self.pending = self.pending_gain = 0.
        self.check_cash()
        if new_lock:
            need(not self.lock_date and not self.protected, "second lock")
            self.lock_date = date
            self.protected = min(FLOOR, self.free)
            self.free -= self.protected
        self.check_cash()

    def buy(self, date, plan, prices, orders):
        need(plan < date and self.pending == 0., "purchase chronology")
        for s,amount in sorted(orders.items()):
            need(amount>0., "zero order")
            charge = 1 + self.rate*amount
            basis = amount+charge
            qty = amount/prices[s]
            self.free -= basis
            self.held[s] = self.held.get(s, 0.) + qty
            self.basis[s] = self.basis.get(s, 0.) + basis
            self.trades.append(dict(**self.tags, planned=plan, filled=date, settled=date, ticker=s,
                                    side="buy", gross=amount, units=qty, fee=charge, basis=basis,
                                    realized=0., closed=0))
        self.check_cash()

    def month(self, prior, block, picks):
        prior_date, mark = prior
        month = block[0][0][:7]
        need(prior_date < block[0][0] and not self.pending and len(block)>=5, "month chronology")
        started = bool(self.trigger)
        active = started and self.policy not in ("retain", "lock_keep")
        new_lock = started and not self.lock_date and self.policy in ("lock", "lock_keep", "float", "eight")
        opening = self.last
        request = min(BILL, cents(opening-FLOOR)) if active else 0.
        reserve = min(request+BILL, cents(opening-FLOOR)) if active and self.policy=="float" else request
        reset = not self.months or (self.strategy.startswith("drift") and month.endswith("-01"))
        targets = picks if reset else None
        if new_lock and not reset:
            total = math.fsum(mark[s]*q for s,q in self.held.items())
            targets = {s:mark[s]*q/total for s,q in self.held.items()}
        selected = set(self.held).union(targets or {})
        for s in selected:
            need(s in mark and mark[s]>0, "missing prior mark " + s)
        sales = sell_units(self.held, mark, targets, self.free, reserve, self.rate, new_lock)
        buy_day = (4 if started and self.scenario=="late" else 3) if sales else 0
        planned, buys = prior_date, {}
        if not sales:
            buys = buy_dollars(self.held, mark, targets, max(0.,self.free-(FLOOR if new_lock else 0.)), reserve, self.rate)
        first_trade = len(self.trades)
        if active and self.phase_dd is None:
            self.phase_dd = Decline(opening, prior_date)
        paid = 0.
        low, high, breach_count = math.inf, 0., 0
        for j,(date,prices) in enumerate(block):
            need(selected <= prices.keys(), "missing selected price " + date)
            if j==0 and sales:
                self.sell(date, prior_date, block[buy_day][0], prices, sales)
            if j==buy_day:
                self.settle(date, new_lock)
                self.buy(date, planned, prices, buys)
            gross = math.fsum(q*prices[s] for s,q in self.held.items())
            exit_fee = len(self.held) + self.rate*gross
            net = self.protected+self.free+self.pending + (gross-exit_fee)
            need(math.isfinite(net) and net>=-EPS, "invalid net")
            if j==3:
                prepay_net, prepay_cash = net, self.free
                settled_gain = self.realized-self.pending_gain
                if active and not (new_lock and not self.lock_date):
                    paid = payment(request, self.free, net)
                    self.free -= paid
                    self.paid += paid
                    net -= paid
                    self.check_cash()
                    need(not paid or net>=FLOOR-EPS, "payment broke threshold")
            if sales and j==buy_day-1:
                planned = date
                buys = buy_dollars(self.held, prices, targets, max(0.,self.free+self.pending-(FLOOR if new_lock else 0.)),
                                   max(0.,reserve-paid), self.rate)
            self.dd.update(date, net)
            self.total_dd.update(date, net+self.paid)
            if active:
                self.phase_dd.update(date, net)
                breach_count += int(net < FLOOR-EPS)
            low, high = min(low,net), max(high,net)
        open_gain = gross-exit_fee-math.fsum(self.basis.values())
        need(abs(net + self.paid-self.capital-self.realized-open_gain) < EPS, "basis mismatch")
        need(not self.pending and self.protected>=0., "unsettled month")
        if not self.cross and net>=TRIGGER:
            self.cross, self.cross_value = date, net
        if not self.trigger and ((self.policy=="eight" and len(self.months)==95) or
                                 (self.policy != "eight" and self.cross)):
            self.trigger, self.trigger_value, self.trigger_realized = date, net, self.realized
        orders = self.trades[first_trade:]
        self.months.append(dict(**self.tags,month=month,opening=opening,closing=net,gain=net+paid-opening,
                                active=int(active),request=request,paid=paid,fees=math.fsum(r["fee"] for r in orders),
                                buys=len(buys),sales=len(sales),closures=sum(r["closed"] for r in orders),
                                free=self.free,protected=self.protected,realized=self.realized,open_gain=open_gain,
                                exit_fee=exit_fee,drawdown=self.dd.pct,bill_date=block[3][0] if active else "",
                                prepay_net=prepay_net,prepay_cash=prepay_cash,payment_day_realized=settled_gain,
                                request_gap=(BILL-request) if active else 0.,cash_or_cap_gap=request-paid,
                                bill_short=(BILL-paid) if active else 0.,daily_min=low,daily_max=high,
                                under_floor=breach_count,open_count=len(self.held),open_gross=gross,
                                open_basis=math.fsum(self.basis.values()),turnover=math.fsum(r["gross"] for r in orders),
                                total_paid=self.paid,economic_dd=self.total_dd.pct,
                                settled_profit_gap=max(0.,self.paid-max(0.,settled_gain)) if active else 0.,
                                prior_gain_draw=max(0.,self.trigger_value-net) if active else 0.,
                                trigger=self.trigger,cross=self.cross,lock_date=self.lock_date))
        self.last = net


def run(spans, schedule, strategy, cost, policy, scenario, start, capital=40000.):
    k = 13+start
    book = Account(strategy, cost, policy, scenario, spans[k][0][0][:7], capital)
    previous = spans[k-1][-1]
    for block in spans[k:]:
        if book.trigger and scenario=="gap":
            block = [(d,{s:0.9*x for s,x in p.items()}) for d,p in block]
        book.month(previous, block, schedule[strategy][int(block[0][0][:4])])
        previous = block[-1]
    need(abs(math.fsum(r["gain"] for r in book.months)-book.last-book.paid+capital)<EPS, "gain identity")
    return book
