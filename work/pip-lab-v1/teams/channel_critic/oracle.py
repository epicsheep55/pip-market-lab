"""PIP-115. A small synthetic clock with no external data input or connection code."""
from dataclasses import dataclass
from fractions import Fraction

START = 1711929600   # 1 April 2024 at 00 UTC
PRICE = 1_000_000
P = 620_000
INITIAL = 8_000_000
J, Y, R = ('JUPUSDT','PYTHUSDT','RAYUSDT')
NAMES = (J,Y,R)
RATES = {
    'standard': (50,21_000,True), 'ceiling': (50,50_000,True),
    'stress': (150,50_000,True), 'existing': (50,21_000,False), 'free': (0,0,False)}


def at(hour):
    return START + 3600*hour


def micro(lamports):
    units = Fraction(lamports*60, 1000)
    assert units.denominator == 1
    return int(units)


@dataclass(frozen=True)
class Terms:
    factor: Fraction
    fee: int
    deposit: int

    @property
    def debit(self):
        return P + self.fee + self.deposit

    def net_sale(self, opened, sold):
        quantity = P * self.factor / opened
        return int(quantity * sold * self.factor) - self.fee

    def stopped(self, opened, low):
        return self.net_sale(opened,low) <= Fraction(17,20)*self.debit

    def allowed(self,cash):
        reverse = self.net_sale(PRICE,PRICE) + self.fee
        return (self.debit <= 800_000 and 10*self.debit <= cash
                and reverse - 2*self.fee >= Fraction(19,20)*P
                and min(Fraction(97,100)*P, reverse) - self.fee > Fraction(17,20)*self.debit)


def terms(cost, paid=False):
    haircut,leg,lock = RATES[cost]
    return Terms(1-Fraction(haircut,10_000),micro(leg),micro(298*2_575) if lock and not paid else 0)


@dataclass(frozen=True)
class Bar:
    opening: int
    high: int
    low: int
    close: int


FLAT = Bar(PRICE,PRICE,PRICE,PRICE)


class Example:
    """Relative hourly clock. Absent overrides are deliberately flat synthetic bars."""
    def __init__(self, end=120, names=NAMES):
        assert 102 <= end <= 240 and end % 6 == 0
        self.end = end
        self.names = tuple(sorted(names))
        self.edits = {}

    def edit(self,t,asset=J,*,opening=PRICE,high=None,low=None,close=PRICE):
        high = max(opening,close) if high is None else high
        low = min(opening,close) if low is None else low
        assert 0 < low <= min(opening,close) and max(opening,close) <= high
        self.edits[asset,t] = Bar(opening,high,low,close)
        return self

    def signal(self,d=0,asset=J,close=1_010_000):
        return self.edit(d-1,asset,close=close)

    def gap(self,t,asset=J):
        self.edits[asset,t] = None
        return self

    def bar(self,asset,t):
        assert -126 <= t < self.end
        return self.edits.get((asset,t), FLAT)

    def test(self,asset,t,entry):
        history = [self.bar(asset,i) for i in range(t-(126 if entry else 66),t)]
        if None in history:
            return None
        baseline = history[:-6]
        close = history[-1].close
        if entry:
            return close > max(b.high for b in baseline)
        return close < min(b.low for b in baseline)


def passive(example, cost, asset):
    price = terms(cost)
    if not price.allowed(INITIAL):
        return INITIAL
    reads = [example.bar(asset,i) for i in range(1,example.end)]
    if None in reads:
        return None
    return INITIAL - price.debit + price.net_sale(reads[0].opening,reads[-1].opening)


def fits(decision,end):
    return decision+97 < end


def run(example, mode='channel', cost='standard'):
    """Only generated 102–240 hour toy histories. No archive, route or signal imports."""
    assert type(example) is Example and mode in ('channel','hold')
    cash, fees, locked, blocked = INITIAL,0,0,0
    ledger,paid = [],set()
    pending = lot = unknown = None
    cancel = 0
    signals,selected = [],[]
    for t in range(example.end):
        occupied = lot is not None
        if pending:
            d,name,prices = pending
            assert t == d+1 and not occupied
            pending = None
            fill = example.bar(name,t)
            if fill is None:
                cancel += 1
            else:
                cash -= prices.debit
                fees += prices.fee
                locked += prices.deposit
                paid.add(name)
                lot = (name,d,t,fill.opening,prices)
                selling = (t+96,'hold',None) if mode == 'hold' else (example.end-1,'end',None)
        if occupied and selling[0] == t:
            name,d,buy,entry,prices = lot
            bar = example.bar(name,t)
            if bar is None:
                unknown = 'exit_missing'
                break
            _,reason,limit = selling
            price = bar.opening if limit is None else min(bar.opening,limit)
            credit = prices.net_sale(entry,price)
            cash += credit
            fees += prices.fee
            ledger.append([name,at(d),at(buy),at(t),reason,prices.debit,credit,credit-prices.debit])
            lot = None
        if t%6 == 0:
            choices = [name for name in example.names if example.test(name,t,True)]
            signals.extend((t,name) for name in choices)
            if occupied:
                if lot and mode == 'channel':
                    decision = example.test(lot[0],t,False)
                    if decision is None:
                        unknown = 'exit_history_missing'
                        break
                    if decision and t+1 <= selling[0] and selling[1] == 'end':
                        selling = (t+1,'channel',None)
            elif choices and fits(t,example.end):
                name = choices[0]
                selected.append((t,name))
                prices = terms(cost,name in paid)
                if prices.allowed(cash):
                    pending = (t,name,prices)
                else:
                    blocked += 1
        if lot:
            name,d,buy,entry,prices = lot
            bar = example.bar(name,t)
            if bar is None:
                unknown = 'held_missing'
                break
            if prices.stopped(entry,bar.low):
                selling = (t+1,'stop',bar.low)
    assert pending is None and (lot is None) == (unknown is None)
    realized = [trade[-1] for trade in ledger]
    assert cash == INITIAL + sum(realized) - (lot[-1].debit if lot else 0)
    comparison = dict(cash=cash if unknown is None else None, sales=len(ledger),
                      positive=sum(change>0 for change in realized),
                      stops=sum(trade[4]=='stop' for trade in ledger), fees=fees, locked=locked,
                      blocked=blocked, unresolved=unknown is not None, best=max(realized,default=None),
                      ledger=ledger,passive={name:passive(example,cost,name) for name in example.names})
    return dict(comparison=comparison, extra=dict(unresolved_reason=unknown, spendable=cash,
                missing_entry=cancel, signals=signals, selected=selected))
