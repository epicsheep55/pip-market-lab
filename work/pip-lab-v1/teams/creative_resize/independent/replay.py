"""Recreate the 168 Keep paths from raw calendars. No lead or upstream imports."""
from collections import Counter, namedtuple
from datetime import date
from fractions import Fraction
import json
import sys
from panel import (HERE, TEAM, SOURCE, ORIGINAL, TICKERS, DAY, LAST, as_csv, digest, emit,
                   encode, panel, ranking, require)

WINDOWS = {'early': (date(2020,1,1), date(2023,12,31)), 'later': (date(2024,1,1),LAST)}
FEES = {'standard':(20,6200), 'stress':(50,12400)}
SIZES = {'Fixed62':(620000,), 'Fixed42':(420000,),
         'Flexible':tuple(range(620000,419999,-10000))}
KEYS = ('window','cost','mode','excluded','haircut')
INITIAL = 8_000_000
Lot = namedtuple('Lot','entry price stake')


def ticket(mode, settled, cash, fixed):
    # Search whole-cent tickets instead of reverse engineering a rounded cap.
    for size in SIZES[mode]:
        debit = size + fixed
        if debit <= min(820000, cash) and debit * 10 <= settled:
            return size
    return 0


def credit(stake, num, den, bp, haircut):
    require(num > 0 and den > 0, 'no valuation possible')
    return stake * num * (10000-bp)**2 * (10000-haircut) // (den * 10**12)


def best_draw(daily):
    # A larger dollar draw need not be the largest relative decline.
    idx = max(range(len(daily)),key=lambda i:Fraction(daily[i]['draw'],daily[i]['high']))
    row = daily[idx]
    anchor = row['high']
    when = next((r['date'] for r in daily[:idx+1] if r['equity'] == anchor), daily[0]['date'])
    recovery = next((r['date'] for r in daily[idx+1:] if r['equity'] >= anchor), None)
    return dict(peak=daily[-1]['high'], worst_usd_micro=max(r['draw'] for r in daily),
                drawdown_pct=round(100*row['draw']/anchor,9), from_peak=when, trough=row['date'],
                recovery=recovery)


def simulate(data, signals, window, cost, mode, excluded, haircut):
    key = dict(window=window, cost=cost, mode=mode, excluded=excluded, haircut=haircut)
    first, last = WINDOWS[window]
    bp, fixed = FEES[cost]
    holdings = {}
    sales, declined, daily, decisions = [], [], [], []
    cash = high = INITIAL
    closed_profit = held_days = lot_days = most = 0
    years = Counter({str(year):0 for year in range(first.year,last.year+1)})
    assets = Counter()
    buy_minimum_failures = sell_minimum_failures = 0
    for day_offset in range((last-first).days+1):
        d = first + DAY*day_offset
        disposed = set()

        def close(ticker, reason, numerator, denominator):
            nonlocal cash, closed_profit, sell_minimum_failures
            require(ticker not in disposed, 'second sale of same name')
            disposed.add(ticker)
            lot = holdings.pop(ticker)
            amount = credit(lot.stake,numerator,denominator,bp,haircut)
            gross = lot.stake*numerator//denominator - lot.stake
            net = amount-lot.stake-fixed
            cash += amount
            closed_profit += net
            years[str(d.year)] += net
            assets[ticker] += net
            sell_minimum_failures += lot.stake*numerator < denominator * (1_000_000 if ticker == 'DOGE' else 5_000_000)
            sales.append(dict(**key,ticker=ticker,entry=str(lot.entry),exit=str(d),reason=reason,
                              stake=lot.stake,gross=gross,net=net,cash=cash,costs=gross-net,
                              fixed=fixed,credit=amount,realized=INITIAL+closed_profit,
                              sequence=len(sales)+1,elapsed=(d-lot.entry).days))

        for s in sorted(holdings):
            p, q = holdings[s].price, data[s][d].opening
            if 20*q <= 17*p:
                close(s,'gap',q,p)
        if d in signals:
            movers = signals[d]
            for s in sorted(set(holdings).difference(movers[:5])):
                close(s,'rank',data[s][d].opening,holdings[s].price)
            if len(movers) >= 6:
                for s in movers[:3]:
                    if len(holdings) == 3:
                        break
                    if s in disposed or s in holdings:
                        continue
                    capital = INITIAL + closed_profit
                    size = ticket(mode,capital,cash,fixed)
                    if not size:
                        declined.append(dict(**key,date=str(d),ticker=s,free=cash,settled=capital,
                                             required=min(SIZES[mode])+fixed,limit=min(cash,820000,capital//10)))
                        continue
                    cash -= size+fixed
                    buy_minimum_failures += size < (1_000_000 if s == 'DOGE' else 5_000_000)
                    holdings[s] = Lot(d,data[s][d].opening,size)
            decisions.append(dict(**key,date=str(d),known_close=str(d-2*DAY),positive=len(movers),
                                  top3=' '.join(movers[:3]),open_after=' '.join(sorted(holdings))))
        most = max(most,len(holdings))
        held_days += int(bool(holdings))
        lot_days += len(holdings)
        for s in sorted(holdings):
            if 20*data[s][d].low <= 17*holdings[s].price:
                close(s,'stop',17,20)
        if d == last:
            for s in sorted(holdings):
                close(s,'end',data[s][d].close,holdings[s].price)
        settled = INITIAL + closed_profit
        require(0 <= cash and cash + sum(x.stake+fixed for x in holdings.values()) == settled,
                'open positions and settled capital do not reconcile')
        require(len(holdings) <= 3 and excluded not in holdings, 'eligibility')
        marked = cash + sum(credit(x.stake, data[s][d].close,x.price,bp,haircut)
                            for s,x in holdings.items())
        high = max(high,marked)
        daily.append(dict(**key,date=str(d),positions=len(holdings),cash=cash,settled=settled,
                          equity=marked,high=high,draw=high-marked))
    stakes = [r['stake'] for r in sales]
    require(not holdings and cash == INITIAL+sum(assets.values()) == INITIAL+sum(years.values()), 'open exit')
    require(sum(r['credit']-r['stake']-r['fixed'] for r in sales) == closed_profit, 'receipts')
    require(max(stakes) <= 620000 and min(stakes) >= 420000, 'stake outside bounds')
    account = dict(**key,sales=len(sales),wins=sum(r['net']>0 for r in sales),
                   gross=sum(r['gross'] for r in sales),net=closed_profit,
                   fees=sum(r['costs'] for r in sales),fixed=fixed*len(sales),final=cash,
                   rejected=len(declined),denied_days=len({r['date'] for r in declined}),
                   stops=sum(r['reason'] in ('stop','gap') for r in sales),
                   without_best=closed_profit - max(0,max(r['net'] for r in sales)),
                   without_year=closed_profit - max(years.values()),
                   max_positions=most,held_days=held_days,lot_days=lot_days,**best_draw(daily),
                   missing=0,min_stake=min(stakes),max_stake=max(stakes),
                   below62=sum(n<620000 for n in stakes))
    extra = dict(**key,years=dict(years),assets=dict(assets),buy_minimum=buy_minimum_failures,
                 sell_minimum=sell_minimum_failures,spend=sum(stakes)+len(stakes)*fixed,
                 received=sum(r['credit'] for r in sales),
                 best=max(sales,key=lambda r:r['net'])['sequence'])
    return account, sales, declined, daily, decisions, extra


def rerun():
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    data = panel()
    accounts, sales, denied, marks, decisions, parts = [], [], [], [], [], []
    for window,(start,finish) in WINDOWS.items():
        for omission in ['',*TICKERS]:
            mondays = [start+i*DAY for i in range((finish-start).days-5)
                       if (start+i*DAY).weekday() == 0]
            signals = {d:ranking(data,d,omission) for d in mondays}
            for cost in FEES:
                for mode in SIZES:
                    for haircut in ((0,) if omission else (0,15)):
                        a,s,b,m,t,k = simulate(data,signals,window,cost,mode,omission,haircut)
                        accounts.append(a)
                        sales.extend(s)
                        denied.extend(b)
                        parts.append(k)
                        if not omission:
                            marks.extend(m)
                            decisions.extend(t)
    require(len(accounts) == 168 and len(marks)==30312, 'case or calendar count')
    return dict(accounts=accounts,sales=sales,declined=denied,daily=marks,decisions=decisions,parts=parts)


def preseal(result):
    parts = {}
    for k,records in result.items():
        payload = encode(records) if k == 'parts' else as_csv(records)
        parts[k] = dict(rows=len(records),sha256=digest(payload))
    return dict(utc_date='2026-12-28',plan=digest((TEAM/'Plan.md').read_bytes()),
                frozen=digest((TEAM/'Freeze.json').read_bytes()), panel=SOURCE,
                original_computed=ORIGINAL,code={f:digest((HERE/f).read_bytes()) for f in
                ['Scope.md','replay.py','panel.py']},data=parts)


if __name__ == '__main__':
    results = rerun()
    emit('Independent.csv', as_csv(results['accounts']))
    emit('Sealed.json', encode(preseal(results)))
    print({k:len(v) for k,v in results.items()})
