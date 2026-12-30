"""A single unlevered account. No fills outside scheduled session events."""
from decimal import Decimal as D, ROUND_FLOOR
from market import DAY, NAMES, check

CAPITAL, MONTHLY, CENT, UNIT = D(40000), D(4000), D('.01'), D('1e-8')
ZERO = D(0)
RATES = {'Base':(D('.0005'),)*4 + (D('.002'),)*2,
         'Stress':(D('.002'),)*4 + (D('.005'),)*2}
SLOTS = range(6)
TOL = D('1e-31')

def floor(x, step=CENT):
    return x.quantize(step, rounding=ROUND_FLOOR)

class MissingSale(Exception):
    """Explicitly withhold a path. An unknown exit is not an investment loss or a skipped trade."""

class Book:
    def __init__(self, span, policy, cost, mode, start):
        self.key = dict(span=span, policy=policy, cost=cost, mode=mode)
        self.draw = mode=='Draw'
        self.rates = RATES[cost]
        self.cash = self.high = self.previous = CAPITAL
        self.pending = self.fees = self.paid = self.real = self.dd = self.dd_dollars = ZERO
        self.peak = self.trough = self.high_date = start-DAY
        self.qty = [ZERO]*6
        self.basis = [ZERO]*6
        self.realized = [ZERO]*6
        self.rows = []
        self.tickets = []
        self.keep_detail = span=='Long'
        self.peak_coins = ZERO
        self.count_days = 0

    def verify(self):
        check(min(self.cash, self.pending, *self.qty, *self.basis)>=0, 'overdrawn')
        check(all(bool(x)==bool(y) for x,y in zip(self.qty,self.basis)), 'orphan basis')
        check(abs(self.cash+self.pending+self.paid+sum(self.basis)-self.real-CAPITAL)<TOL, 'ledger')

    def value(self, marks):
        values = [self.qty[j]*marks[j] for j in SLOTS]
        gross = self.cash+self.pending+sum(values)
        sell_fees = sum(values[j]*self.rates[j]+(j<4) for j in SLOTS if self.qty[j])
        return gross, gross-sell_fees

    def settle(self):
        self.cash += self.pending
        self.pending = ZERO

    def pay(self, limit, net):
        if not self.draw:
            return ZERO
        amount = floor(max(ZERO, min(limit,self.cash,net-CAPITAL,self.real-self.paid)))
        self.cash -= amount
        self.paid += amount
        self.verify()
        return amount

    def snapshot(self, day):
        self.snap[day] = (self.cash+self.pending+self.paid, self.paid, tuple(self.qty))

    def transact(self, e, j, leg, size):
        buy = leg=='Buy'
        coin = j>=4
        day = e.coin if coin else e.equity
        px = e.values[j]
        rate = self.rates[j]
        flat = int(not coin)
        if buy:
            budget = floor(min(self.cash, size))
            if budget<10:
                return
            amount = floor((budget-flat)/(px*(1+rate)), UNIT)
        else:
            amount = size
        if not amount:
            return
        check(amount>0 and px>0, 'invalid trade')
        gross = px*amount
        cost = flat+gross*rate
        if coin and (amount>e.volume[j-4]*CENT or gross<5):
            if not buy:
                raise MissingSale(f'{day} {leg} {NAMES[j]} failed volume or minimum')
            self.refused += 1
            return
        if buy:
            debited = gross+cost
            check(not self.pending and debited<=budget<=self.cash, 'funding')
            self.cash -= debited
            self.basis[j] += debited
            self.qty[j] += amount
            self.buys += 1
            pnl = ZERO
        else:
            if gross<=cost:
                raise MissingSale(f'{day} {leg} {NAMES[j]} nonpositive proceeds')
            check(amount<=self.qty[j], 'oversell')
            released = self.basis[j] if self.qty[j]==amount else self.basis[j]*amount/self.qty[j]
            self.basis[j] -= released
            self.qty[j] -= amount
            self.pending += gross-cost
            pnl = gross-cost-released
            self.real += pnl
            self.realized[j] += pnl
            self.sales += 1
            self.closed += int(self.qty[j]==0)
        self.fees += cost
        if self.keep_detail:
            self.tickets.append(dict(**self.key, day=day, leg=leg, name=NAMES[j], gross=gross,
                                     charge=cost, realized=pnl, closed=int(not self.qty[j]),
                                     settled_cash=self.cash, pending=self.pending))
        self.snapshot(day)
        self.verify()

    def risk(self, month):
        # Apply transactions at their real calendar dates. Settlement leaves economic cash unchanged.
        for day, marks in month.days:
            if day in self.snap:
                paid_cash, paid, units = self.snap[day]
                held = [(j,n,n*(1-self.rates[j])) for j,n in enumerate(units) if n]
                net_cash = paid_cash-sum(j<4 for j,_,_ in held)
            net = net_cash+sum(n*marks[j] for j,_,n in held)
            if net>self.high:
                self.high = net
                self.high_date = day
            loss = self.high-net
            decline = loss/self.high
            if decline>self.dd:
                self.peak, self.trough, self.dd = self.high_date,day,decline
            self.dd_dollars = max(self.dd_dollars, loss)
            if self.keep_detail and (units[4] or units[5]):
                gross = paid_cash-paid+sum(n*marks[j] for j,n,_ in held)
                self.peak_coins = max(self.peak_coins, (units[4]*marks[4]+units[5]*marks[5])/gross)
            self.count_days += 1
        check(abs(net-self.previous)<TOL, 'daily economic mark at month end')

    def cycle(self, month, weights, terminal):
        check(len(weights)==6 and min(weights)>=0 and sum(weights)<=1+D('1e-45'), 'weights')
        initial = not self.rows
        self.snap = {}
        self.snapshot(month.start)
        self.sales = self.buys = self.closed = self.refused = 0
        gross, net = self.value(month.prior)
        reserve = floor(max(ZERO,min(MONTHLY,net-CAPITAL))) if self.draw and not initial else ZERO
        budgets = [ZERO]*6
        # Use only the preceding marks to determine sale units and maximum buy budgets.
        for j in SLOTS:
            delta = (gross-reserve)*weights[j]-self.qty[j]*month.prior[j]
            if not weights[j]:
                self.transact(month.first,j,'Sell',self.qty[j])
            elif delta<=-10:
                self.transact(month.first,j,'Sell',floor(-delta/month.prior[j],UNIT))
            elif delta>=10:
                budgets[j] = delta
        self.settle()
        if not initial:
            self.rows[-1]['due'] = self.pay(reserve,self.value(month.pay_marks)[1])
            self.snapshot(month.fifth.equity)
        event = month.first if initial else month.fifth
        for j in range(4):
            self.transact(event,j,'Buy',budgets[j])
        limit = D('.1')*self.value(event.values)[0]
        for j in (4,5):
            room = max(ZERO,limit-self.qty[j]*event.values[j])
            self.transact(event,j,'Buy',min(room,budgets[j]))
        pre_terminal = self.value(month.last.values)[1]
        due = ZERO
        if terminal:
            for j in SLOTS:
                self.transact(month.last,j,'End',self.qty[j])
            self.settle()
            check(abs(self.cash-pre_terminal)<TOL, 'terminal discrepancy')
            due = self.pay(MONTHLY,self.cash)
        raw, liquid = self.value(month.last.values)
        economic = liquid+self.paid
        self.rows.append(dict(**self.key,month=month.id,economic=economic,liquid=liquid,
                              change=economic-self.previous,paid=self.paid,due=due,cash=self.cash,
                              basis=sum(self.basis),realized=self.real,fees=self.fees,buys=self.buys,
                              sales=self.sales,closures=self.closed,refused=self.refused,
                              exit_reserve=raw-liquid,open_pnl=liquid+self.paid-CAPITAL-self.real))
        self.previous = economic
        self.verify()
        self.risk(month)

    def finish(self):
        check(not any(self.qty) and not self.pending, 'terminal exposure')
        check(abs(self.cash+self.paid-CAPITAL-self.real)<TOL and abs(sum(self.realized)-self.real)<TOL,
              'realization check')
        check(sum(r['due'] for r in self.rows)==self.paid, 'payout mismatch')
        item = dict(**self.key,economic=self.previous,cash=self.cash,paid=self.paid,fees=self.fees,
                    **{k:sum(r[k] for r in self.rows) for k in ['buys','sales','closures','refused']},
                    full_payments=sum(r['due']==MONTHLY for r in self.rows),
                    gain_months=sum(r['change']>=MONTHLY for r in self.rows),
                    loss_months=sum(r['change']<0 for r in self.rows),max_drawdown=self.dd,
                    dd_peak=self.peak,dd_trough=self.trough,dd_dollars=self.dd_dollars,
                    days=self.count_days,peak_coin_fraction=self.peak_coins if self.keep_detail else '',
                    worst=min(r['change'] for r in self.rows),best=max(r['change'] for r in self.rows),
                    **{n+'_pnl':p for n,p in zip(NAMES,self.realized)})
        return item
