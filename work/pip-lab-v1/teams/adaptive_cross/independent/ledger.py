"""Independent calendar event replay of one cash account, with separate receivables."""
from decimal import Decimal as D, getcontext, ROUND_FLOOR, ROUND_HALF_EVEN
from history import COINS, EQUITY, SYMBOLS, DAY, require

getcontext().prec = 50
getcontext().rounding = ROUND_HALF_EVEN
INITIAL = D(40000)
GOAL = D(4000)
ZERO = D(0)
LOT = D('1E-8')
CENT = D('1E-2')
CAP = D('0.1')


def down(x, step=CENT):
    return x.quantize(step, rounding=ROUND_FLOOR)


class Cashbook:
    def __init__(self, stress):
        self.units = dict.fromkeys(SYMBOLS,ZERO)
        self.cost = self.units.copy()
        self.trading = dict.fromkeys(SYMBOLS,ZERO)
        self.rates = {k: D('.005' if stress else '.002') if k in COINS
                      else D('.002' if stress else '.0005') for k in SYMBOLS}
        self.flat = {k: D(int(k in EQUITY)) for k in SYMBOLS}
        self.funds = INITIAL
        self.owed = self.withdrawn = self.fees = self.traded = ZERO
        self.sells = self.buys = self.closed = self.rejected = 0
        self.peak = INITIAL
        self.dd = self.dollars = ZERO
        self.top_day = self.high = self.low = 'initial'
        self.marks = 0

    def profit(self):
        return sum(self.trading.values())

    def reconcile(self):
        require(min(self.funds, self.owed, *self.units.values(), *self.cost.values()) >= 0, 'Borrowing')
        require(all(bool(self.units[k]) == bool(self.cost[k]) for k in SYMBOLS), 'Bad basis')
        committed = self.funds+self.owed+self.withdrawn+sum(self.cost.values())
        require(abs(INITIAL + self.profit() - committed) < D('1E-32'), 'Nonconservation')

    def value(self, prices, net=True):
        total = self.funds+self.owed
        for k, n in self.units.items():
            if n:
                gross = n*prices[k]
                total += gross
                if net:
                    total -= gross*self.rates[k]+self.flat[k]
        return total

    def risk(self, day, marks):
        here = self.value(marks)+self.withdrawn
        self.marks += 1
        if here > self.peak:
            self.peak = here
            self.top_day = str(day)
        loss = self.peak-here
        self.dollars = max(self.dollars,loss)
        if loss/self.peak > self.dd:
            self.dd = loss/self.peak
            self.high, self.low = self.top_day, str(day)

    def settle(self):
        self.funds += self.owed
        self.owed = ZERO

    def pay(self, reserve, mark):
        require(not self.owed, 'Receivables withdrawn')
        amount = down(max(ZERO, min(self.profit()-self.withdrawn, self.value(mark)-INITIAL,
                                    reserve, self.funds)))
        self.funds -= amount
        self.withdrawn += amount
        require(amount <= GOAL and (not amount or self.value(mark) >= INITIAL), 'Payout breached floor')
        self.reconcile()
        return amount

    def order(self, k, price, volume=None, *, purchase=None, sale=None):
        require((sale is None) != (purchase is None), 'Ambiguous order')
        if purchase is not None:
            require(not self.owed, 'Unsettled purchase')
            budget = down(min(purchase, self.funds))
            if budget < 10:
                return
            n = down((budget-self.flat[k]) / (price*(1+self.rates[k])), LOT)
        else:
            n = sale
        require(n>0 and n == down(n,LOT), 'Fraction')
        gross = n*price
        if k in COINS and (gross < 5 or n*100 > volume):
            require(sale is None, 'Unresolved coin exit')
            self.rejected += 1
            return
        charge = gross*self.rates[k]+self.flat[k]
        self.traded += gross
        self.fees += charge
        if purchase is not None:
            debit = gross+charge
            require(debit <= budget, 'Excess debit')
            self.units[k] += n
            self.cost[k] += debit
            self.funds -= debit
            self.buys += 1
        else:
            credit = gross-charge
            require(credit>0 and n<=self.units[k], 'Invalid exit')
            used = self.cost[k] if n==self.units[k] else (self.cost[k]*n)/self.units[k]
            self.units[k] -= n
            self.cost[k] -= used
            self.owed += credit
            self.trading[k] += credit-used
            self.sells += 1
            self.closed += int(not self.units[k])
        self.reconcile()


def replay(market, allocation, start, stop, stress, draw):
    """Apply daily events in time order. A sale at a coin open precedes its closing mark."""
    journal = Cashbook(stress)
    records = []
    prior = INITIAL
    for m in range(start,stop):
        began = m == start
        ended = m == stop-1
        before = (journal.buys,journal.sells,journal.closed,journal.rejected)
        opening = market.close[market.ends[m-1]]
        weights = allocation[m]
        require(sum(weights.values()) <= D('1.00000000000000000001') and min(weights.values()) >= 0,
                'Leverage or short')
        withheld = down(max(ZERO,min(GOAL,journal.value(opening)-INITIAL))) if draw and not began else ZERO
        base = journal.value(opening,net=False)-withheld
        exits, entries = {}, {}
        for k in SYMBOLS:
            gap = journal.units[k]*opening[k]-base*weights[k]
            if not weights[k] and journal.units[k]:
                exits[k] = journal.units[k]
            elif gap >= 10:
                exits[k] = down(gap/opening[k],LOT)
            elif gap <= -10:
                entries[k] = -gap
        sessions = market.sessions[m]
        sell = sessions[0]
        buy = sessions[0 if began else 4]
        for day in market.days[m]:
            if day == sell+DAY:
                for k in COINS:
                    if k in exits:
                        journal.order(k,market.open[day][k],market.volume[sell-DAY][k],sale=exits[k])
            if day == buy+DAY:
                now = market.stocks[buy] | market.open[day]
                ceiling = CAP*journal.value(now,net=False)
                for k in COINS:
                    if k in entries:
                        allowed = min(entries[k],max(ZERO,ceiling-journal.units[k]*now[k]))
                        old = journal.buys
                        fees = journal.fees
                        journal.order(k,now[k],market.volume[buy-DAY][k],purchase=allowed)
                        if journal.buys > old:
                            require(journal.units[k]*now[k]+(journal.fees-fees) <= ceiling,
                                    'Coin purchase exceeded limit')
            if day == sell:
                for k in EQUITY:
                    if k in exits:
                        journal.order(k,market.stocks[day][k],sale=exits[k])
            if day == buy:
                journal.settle()
                if draw and not began:
                    records[-1]['due'] = journal.pay(withheld,market.close[day-DAY])
                for k in EQUITY:
                    if k in entries:
                        journal.order(k,market.stocks[day][k],purchase=entries[k])
            if ended and day==sessions[-1]:
                for k in EQUITY:
                    if journal.units[k]:
                        journal.order(k,market.stocks[day][k],sale=journal.units[k])
            due = ZERO
            if ended and day==market.ends[m]:
                for k in COINS:
                    if journal.units[k]:
                        journal.order(k,market.close[day][k],market.volume[day-DAY][k],sale=journal.units[k])
                journal.settle()
                if draw:
                    due = journal.pay(GOAL,market.close[day])
            journal.risk(day,market.close[day])
        journal.reconcile()
        require(journal.owed == 0, 'Unexpected month-end receivable')
        liquid = journal.value(market.close[market.ends[m]])
        economic = liquid+journal.withdrawn
        records.append(dict(month=str(market.ends[m])[:7],economic=economic,liquid=liquid,
                            change=economic-prior,paid=journal.withdrawn,due=due,cash=journal.funds,
                            basis=sum(journal.cost.values()),realized=journal.profit(),fees=journal.fees,
                            buys=journal.buys-before[0],sales=journal.sells-before[1],
                            closures=journal.closed-before[2],refused=journal.rejected-before[3]))
        prior = economic
    require(not any(journal.units.values()) and not journal.owed and not any(journal.cost.values()),
            'Unclosed terminal position')
    require(journal.withdrawn == sum(r['due'] for r in records), 'Payout assignment')
    require(abs(INITIAL+sum(r['change'] for r in records)-prior) < D('1E-30'), 'Economic reconciliation')
    summary = dict(economic=prior,cash=journal.funds,paid=journal.withdrawn,fees=journal.fees,
                   buys=journal.buys,sales=journal.sells,closures=journal.closed,refused=journal.rejected,
                   full_payments=sum(r['due']==GOAL for r in records),
                   gain_months=sum(r['change']>=GOAL for r in records),
                   loss_months=sum(r['change']<0 for r in records),
                   max_drawdown=journal.dd,peak=journal.high,trough=journal.low,
                   daily_marks=journal.marks,max_loss=journal.dollars,turnover=journal.traded,
                   **journal.trading)
    return records,summary
