"""Frozen independent daily ledger adapted only for a one-way payout switch."""
from history import COINS, EQUITY, SYMBOLS, DAY, require
from ledger import Cashbook, ZERO, INITIAL, GOAL, CAP, LOT, D, down


def waiting(market, allocation, stress):
    """Apply daily events in time order. A sale at a coin open precedes its closing mark."""
    start, stop = 0, 78
    trigger = None
    level = None
    draw = False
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
                if draw or journal.funds >= 2*INITIAL:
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
        if not draw and economic >= 2*INITIAL:
            require(journal.withdrawn == due,'Cash sent before trigger')
            draw = True
            trigger = m
            level = economic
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
    return records,summary,trigger,level
