"""Recalculate held shares, round-trip charges and cash dates under each protocol."""
from dataclasses import dataclass
from functools import lru_cache
from basket import Basket, D, Z, TINY, RATES, cents, equal, read

CALENDAR, TARGETS = read()
SESSIONS = tuple(CALENDAR)
MONEY = D(40000)
BILL = D(4000)
METHODS = ('blend','leader','spy','qqq','cash','blend_no_spy')
NAMES = ('start','strategy','cost','contribution','policy','shock','omit')
POLICIES = ('original', 'sale_only', 'gap', 'bridge')
SHOCKS = ('steady','first','consecutive','bookends')


@dataclass(frozen=True)
class Block:
    """Output of one month, before the external deposit or actual allocation debit."""
    cash: D
    holdings: tuple
    wait: bool
    net: D
    low: D
    high: D
    fall: D
    volume: D
    fees: D
    receipts: D
    buys: int
    sales: int
    exits: int
    exposure: D
    buy_day: str
    partial: D
    sold: D
    symbol: str
    min_before_commitment: D


def partial_sale(book, prices, before, principal, need):
    cap = max(Z, cents(before - principal))
    amount = min(cap, need)
    if amount <= book.cash:
        return amount, Z, ''
    # A small sale of a surviving holding adds exactly one fixed fee to the
    # hypothetical liquidation cost of the whole account. Cash needs no sale.
    amount = max(cents(book.cash), max(Z, min(need, cap - 1)))
    if amount <= book.cash:
        return amount, Z, ''
    held = book.quotes(prices)
    largest = min(held, key=lambda s: (-held[s],s))
    gross = (amount + 1 - book.cash) / (1 - book.rate)
    assert 0 < gross < held[largest]
    book.post(prices, {largest: -gross})
    equal(book.cash, amount)
    equal(book.net(prices), before - 1)
    return amount, gross, largest


@lru_cache(maxsize=45000)
def trade(ym, fund, cost, cash, holdings, wait, sweep, partial_capital, partial_need):
    """This cache is keyed on all trade inputs, never future data or payment success."""
    desired = TARGETS[fund,ym]
    days = CALENDAR[ym]
    book = Basket(cash, RATES[cost], dict(holdings))
    sold_now = book.trim(days[0][1], desired)
    buy_index = 3 if wait or sold_now else 0
    high = fall = exposure = amt = sold = Z
    low = D('Infinity')
    symbol = ''
    final_sale = False
    for j, (_, prices) in enumerate(days):
        if j == buy_index:
            book.add(prices, desired)
        market = sum((q * prices[s] for s, q in book.units.items()), Z)
        exposure += market
        net = book.cash + market * (1 - book.rate) - len(book.units)
        if j == len(days) - 1:
            if sweep == 'full':
                final_sale = book.sell_all(prices)
                equal(net, book.cash)
                net = book.cash
            if sweep == 'partial':
                amt, sold, symbol = partial_sale(book, prices, net, partial_capital, partial_need)
                final_sale = sold > 0
                net = book.net(prices)
        assert net > 0
        high = max(high, net)
        low = min(low, net)
        fall = max(fall, 1 - net / high)
    orders = book.trades
    equal(orders.charges, orders.buys + orders.sells + book.rate * orders.volume)
    equal(book.cash - cash, orders.receipts)
    return Block(book.cash, tuple(sorted(book.units.items())), final_sale, net,
                 low, high, fall, orders.volume, orders.charges, orders.receipts,
                 orders.buys, orders.sells, orders.exits, exposure / len(days),
                 days[buy_index][0] if orders.buys else '', amt, sold, symbol, low)


def absences(name, last):
    return {'steady': (), 'first': (61,), 'consecutive': (61,62), 'bookends': (61,last)}[name]


def replay(key, blank=(), *, missed=None, early=False, target=BILL):
    start, strategy, cost, contribution, policy, shock, omit = key
    dates = SESSIONS[SESSIONS.index(start):]
    if missed is None:
        missed = absences(shock, len(dates))
    external = D(contribution)
    reserving = policy in {'bridge', 'gap', 'partial'}
    seed = BILL - external if policy == 'gap' else BILL
    if policy == 'gap':
        target = seed
    principal = basis = invested = balance = MONEY
    carry = extra = pending = earned = paid = gain = receipts = Z
    wealth_index = peak = D(1)
    drawdown = under = Z
    holdings = ()
    lag = False
    history = []
    for n, ym in enumerate(dates, 1):
        saving = n <= 60
        wage = Z if n in missed else external
        deposit = wage if saving else Z
        income = wage - deposit
        opening = invested
        carry_in = carry
        release = pending
        due = Z if saving else BILL
        available = carry_in if early else carry_in + release + income
        payment = min(due, available)
        leftover = carry_in + release + income - payment
        assert leftover >= 0 and payment <= due
        if reserving:
            carry = leftover
        else:
            extra += leftover
        if early and n == 62:
            assert payment <= history[60]['income']
        request = Z
        if n == 59 and reserving:
            request = seed
        elif not saving:
            request = max(target - carry, Z) if reserving else BILL - income
        sweep = 'hold'
        if not saving or (n == 59 and policy != 'original'):
            sweep = 'partial' if policy == 'partial' and n < len(dates) else 'full'
        partial_args = (principal, request) if sweep == 'partial' else (Z, Z)
        fund = 'cash' if ym in blank else strategy
        block = trade(ym, fund, cost, balance, holdings, lag, sweep, *partial_args)
        # A market month changes the unit price. Deposits and earmarks change
        # units afterward. Concatenate this month's local peak and trough to
        # the peak over previous months to recover the daily maximum decline.
        drawdown = max(drawdown, block.fall, 1 - wealth_index * block.low / (opening * peak))
        peak = max(peak, wealth_index * block.high / opening)
        wealth_index *= block.net / opening
        under = max(under, principal - block.low)
        month_gain = block.net - opening
        surplus = max(Z, cents(block.net - principal))
        allocation = block.partial if sweep == 'partial' else min(request, surplus)
        if allocation:
            assert block.net + TINY >= principal + allocation
            assert block.cash + TINY >= allocation
        balance = block.cash - allocation + deposit
        if -TINY < balance < 0:
            balance = Z
        assert balance >= 0
        invested = block.net - allocation + deposit
        holdings, lag, pending = block.holdings, block.wait, allocation
        paid += payment
        gain += month_gain
        receipts += block.receipts
        earned += wage
        principal += deposit
        assets = invested + carry + extra + pending
        equal(assets + paid, basis + earned + gain)
        if strategy == 'cash':
            assert month_gain == pending == block.fees == 0
        if n == 60:
            assert not pending and not paid and carry == history[58]['allocated']
        if n == 61:
            assert payment == min(BILL, carry_in + (0 if early else income))
        if policy in ('original','sale_only'):
            assert carry == 0
        if n <= 60:
            assert paid == 0 and principal == MONEY + n * external
        else:
            assert not deposit and principal == MONEY + 60 * external
        row = dict(n=n, month=ym, opening=opening, closing=invested, supplied=principal,
                   gain=month_gain, earned=wage, deposit=deposit, income=income,
                   allocated=allocation, released=release, pending=pending,
                   release_day=CALENDAR[ym][3][0] if release else '', carry=carry, excess=extra,
                   bill=due, paid=payment, gap=due - payment, fees=block.fees, buys=block.buys,
                   sales=block.sales, full_sales=block.exits, turnover=block.volume,
                   exposure=block.exposure, drawdown=drawdown, peak_principal_gap=under,
                   carry_in=carry_in, assets=assets, ask=request, liquidation=block.net,
                   buy_day=block.buy_day, delay=int(block.wait), partial_sale=block.sold,
                   sale_symbol=block.symbol, portfolio_cash=balance, min_value=block.low,
                   unit=wealth_index)
        history.append(row)
    equal(receipts, gain)
    equal(balance, invested)
    assert not holdings
    return history


def total(rows, field):
    return sum((r[field] for r in rows), Z)


def rolling(rows):
    return [(total(rows[i:i+12], 'gain'), i) for i in range(len(rows) - 11)]


def windows(rows):
    assert len(rows) == 114
    out = {}
    for name, allowed in [('best', rows), ('spending', rows[60:]), ('saving', rows[:60])]:
        value, start = max(rolling(allowed), key=lambda t:t[0])
        out[name] = tuple(r['month'] for r in allowed[start:start+12]), value
    return out


def summarize(h):
    last, spend = h[-1], h[60:]
    values = rolling(h)
    top, bottom = max(values, key=lambda t:t[0]), min(values, key=lambda t:t[0])
    bad = min(h, key=lambda r:r['gain'])
    summed = total(h, 'gain')
    released, allocated = total(h,'released'), total(h,'allocated')
    switch = h[59]['assets']
    change = last['assets'] - switch
    first_short = next((r['month'] for r in spend if r['gap']), '')
    equal(allocated, last['pending'] + released)
    equal(summed, last['closing'] + allocated - last['supplied'])
    equal(change, total(spend,'gain') + total(spend,'income') - total(spend,'paid'))
    return dict(months=len(h), end=last['month'], spending_months=len(spend),
                total_earned=total(h,'earned'), deposits=total(h,'deposit'), supplied=last['supplied'],
                income=total(spend,'income'), final_cash=last['closing'], gain=summed,
                average_gain=summed/len(h), first_12_gain=total(h[:12],'gain'),
                first_16_gain=total(h[:16],'gain'), after_12_gain=total(h[12:],'gain'),
                last_12_gain=total(h[-12:],'gain'), last_month_gain=last['gain'],
                months_4k=sum(r['gain']>=4000 for r in h), losing_months=sum(r['gain']<0 for r in h),
                worst_month=bad['month'], worst_gain=bad['gain'], drawdown=last['drawdown'],
                max_below_principal=last['peak_principal_gap'], fees=total(h,'fees'),
                turnover=total(h,'turnover'), buys=total(h,'buys'), sales=total(h,'sales'),
                full_sales=total(h,'full_sales'), best_rolling_gain=top[0],
                best_rolling_end=h[top[1]+11]['month'], worst_rolling_gain=bottom[0],
                worst_rolling_end=h[bottom[1]+11]['month'], rolling_count=len(values),
                hits_48k=sum(v>=48000 for v,_ in values),
                start_spending_cash=h[59]['closing'], switch_assets=switch,
                spending_phase_gain=total(spend,'gain'), allocated=allocated, released=released,
                pending=last['pending'], carry=last['carry'], excess=last['excess'],
                bill=total(spend,'bill'), paid=total(spend,'paid'), gap=total(spend,'gap'),
                full_bills=sum(r['paid']==BILL for r in spend), first_short=first_short,
                full_from_current=sum(r['gain']+r['income']>=BILL for r in spend),
                final_assets=last['assets'], asset_change=change, opening_wealth_used=max(Z,-change),
                principal_gap=max(Z,last['supplied']-last['closing']), first_paid=spend[0]['paid'],
                second_paid=spend[1]['paid'], last_paid=spend[-1]['paid'],
                seeded=h[58]['allocated'], seed_date=h[59]['release_day'],
                budget_at_end=last['carry']+last['pending'], phase_fees=total(spend,'fees'),
                sweep_count=sum(r['partial_sale']>0 for r in h),
                sub25_count=sum(0<r['partial_sale']<25 for r in h))
