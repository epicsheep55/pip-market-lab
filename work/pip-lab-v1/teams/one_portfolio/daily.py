"""PIP-240 supplemental daily marks. Use the already-recorded trades unchanged."""
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_roll import (get, table, index, books, write, near, same, HERE, REVIEW, SCORE, SUMMARY,
                          CALENDAR, D, CAP, DUE, Z, read, sha, check)
from inputs import LAB, ASSETS, DAY, stock, old_coin, archive
from model import COSTS, KEY, floor
from study import stable, encode, ALLOWED
PLAN = 'b52a95b8c4805c9ccc87147a37c6f37f35039d713bd439849e49cfe06a1fa4eb'
START, END = date(2020,1,1),date(2026,6,30)

def historic(src):
    schedule, proof = archive(ALLOWED)
    check(proof==src, 'changed inputs')
    spy = stock(read(LAB/'multi_asset'/'Adjusted.csv',src['stock']))
    def coin(a):
        return old_coin(*(read(LAB/'three_places'/f,src['files'][f]) for f in ('prices/'+a+'.csv','support/'+a+'.csv')))
    btc, eth = coin('BTC'),coin('ETH')
    series = []
    prior = START-DAY
    for i in range((END-START).days+1):
        d = START+i*DAY
        if d in spy: prior = d
        check((d-prior).days<5,'holiday carry')
        series.append((d,(spy[prior],btc[d][1],eth[d][1])))
    return series, schedule

def replay(k, ms, orders, summary, series, schedule, dated):
    _,policy,cost,mode = k
    cash = max_nav = CAP
    units = [Z,Z,Z]
    paid = realized = fees = Z
    high_day = 'start'
    trail = []
    releases = []
    values = []
    peak = trough = ''
    decline = dollars = Z
    peak_before = CAP
    data = defaultdict(list)
    for row in orders:
        data[date.fromisoformat(row['date'])].append(row)
    dates = {b.buy.day:(ms[i-1],ms[i]) for i,b in enumerate(schedule) if i}
    purchase_days = {b.ym:(b.buy.day if i else b.sale.day) for i,b in enumerate(schedule)}
    month_ends = {b.end.day:ms[i] for i,b in enumerate(schedule)}
    def mark(px):
        amounts = [n*p for n,p in zip(units,px,strict=True)]
        gross = cash+sum(amounts)
        close = sum(v*r for v,r in zip(amounts,COSTS[cost],strict=True))+int(bool(units[0]))
        return gross, gross-close, amounts
    def release(m, reserve, day, equity):
        nonlocal cash, paid
        limits = {'reserve':D(reserve),'cash':cash,'principal':equity-CAP,'realized':realized-paid}
        amount = floor(max(Z,min(limits.values()))) if mode=='Draw' else Z
        check(amount==D(m['due']), 'payout eligibility '+str(k)+m['month'])
        terminal = day=='after settlement'
        reason = ('keep' if mode=='Keep' else 'full' if amount==DUE else
                  '+'.join(n for n,x in limits.items() if x==min(limits.values())))
        releases.append(dict(zip(KEY,k),month=m['month'],check_day=day,terminal=int(terminal),reserve=reserve,
            settled_before=cash,liquid_before=equity,realized_net_before=realized,prior_paid=paid,
            realized_available=realized-paid,payment=amount,liquid_after=equity-amount,limit=reason))
        if cost=='Base' and policy in ('Mix','Gate','Index'):
            old = dated.pop((policy,mode,m['month']))
            fields = dict(policy=policy,mode=mode,month=m['month'],growth=m['change'],cash_release_check=day if amount else '',
                          earned_payment=amount,paid_through_mark=m['paid'],liquidation_equity=m['liquid'],economic_value=m['economic'])
            same(fields,old,list(fields))
        paid += amount
        cash -= amount
        check(cash>=0 and (not amount or (equity-amount>=CAP and realized>=paid)), 'principal on payment')
    last = None
    for day, px in series:
        if day in dates:
            m, nxt = dates[day]
            check(last is not None,'calendar order')
            reserve = floor(min(DUE,max(Z,D(m['liquid'])-CAP))) if mode=='Draw' else Z
            check(reserve==D(nxt['reserve']), 'reserved from preceding valuation')
            release(m,reserve,str(day),mark(last)[1])
        # Economic marks include all receivables. They cannot fund a debit before the fifth session.
        for tx in data.pop(day,[]):
            asset = ASSETS.index(tx['asset'])
            qty, amount, fee = (D(tx[f]) for f in ('units','amount','fee'))
            check(fee==COSTS[cost][asset]*amount+int(asset==0), 'cost schedule')
            fees += fee
            if tx['phase']=='Buy':
                check(day==purchase_days[str(day)[:7]]+(DAY if asset else DAY*0),'funding clock')
                units[asset] += qty
                cash -= amount+fee
            else:
                units[asset] -= qty
                cash += amount-fee
                realized += D(tx['pnl'])
            check(min(cash,*units)>=0, 'negative quantity or balance')
        if day==END:
            check(not any(units),'unclosed asset')
            release(ms[-1], DUE if mode=='Draw' else Z, 'after settlement',cash)
        gross, liquid, amt = mark(px)
        nav = liquid+paid
        if day in month_ends:
            r = month_ends[day]
            for f, x in dict(gross=gross,liquid=liquid,cash=cash,paid=paid,economic=nav,fees=fees,realized=realized).items():
                check(near(r[f],x), f'month-end mismatch {k} {day} {f}')
        if nav>max_nav:
            max_nav, high_day = nav,str(day)
        gap = max_nav-nav
        if gap/max_nav>decline:
            decline,peak,trough,peak_before = gap/max_nav,high_day,str(day),max_nav
        dollars = max(dollars,gap)
        trail.append((str(day),nav))
        values.append((str(day),amt[1]/gross,amt[2]/gross,(amt[1]+amt[2])/gross))
        last = px
    check(not data and len(releases)==len(ms)==78, 'calendar or trades missing')
    check(near(paid,summary['paid']) and near(cash,summary['cash']) and near(cash+paid-CAP,realized),'terminal accounting')
    check(decline>=D(summary['drawdown'])-D('1e-30'), 'daily peak missed')
    recovery = next((d for d,v in trail if trough and d>trough and v>=peak_before),'')
    out = dict(zip(KEY,k),days=len(trail),economic=cash+paid,drawdown=decline,peak_date=peak,trough_date=trough,
               recovery_date=recovery,max_dollar_decline=dollars,monthly_drawdown=D(summary['drawdown']))
    for j,n in enumerate(('btc','eth','coins'),1):
        when, weight = max(((v[0],v[j]) for v in values),key=lambda p:p[1])
        out[n],out[n+'_date'] = weight, when if weight else ''
    out.update(month_ends=len(ms),worst_peak_value=peak_before if peak else '',
               worst_trough_value=next((v for d,v in trail if d==trough),''),
               below_initial_days=sum(v<CAP for d,v in trail),lowest_economic=min(v for d,v in trail),
               dated_paid=paid-D(ms[-1]['due']),terminal_undated=ms[-1]['due'],
               dated_full=sum(D(r['due'])==DUE for r in ms[:-1]),paid=paid,cash=cash)
    return out,releases

def main():
    read(HERE/'Daily.md',PLAN)
    src = get(HERE,'Score.json',SCORE)
    summary = get(HERE,'Summary.json',SUMMARY)
    calendar = get(REVIEW,'Calendar.json',CALENDAR)
    tx = books(table(HERE,'Orders.csv',src['files']['Orders.csv']))
    months = books(table(HERE,'Months.csv',src['files']['Months.csv']))
    summaries = index(table(HERE,'Summary.csv',summary['files']['Summary.csv']),KEY)
    dated = index(table(REVIEW,'PaymentDates.csv',calendar['calendar']),['policy','mode','month'])
    series, schedule = historic(src['source'])
    rows, events = [],[]
    for k,ms in months.items():
        if k[0]!='Long': continue
        out, payments = replay(k,ms,tx[k],summaries[k],series,schedule,dated)
        rows.append(out)
        events.extend(payments)
    check(not dated and len(rows)==28 and len(events)==78*28, 'all cases')
    packet = dict(method=PLAN,script=sha(read(HERE/'daily.py')),source=SCORE,summary=SUMMARY,calendar=CALENDAR,
        paths=len(rows),days_each=len(series),daily_marks=len(rows)*len(series),reconciled_month_ends=len(events),
        payment_calendar_rows=calendar['months'],files={f:stable(HERE/f,write(rs)) for f,rs in [('Daily.csv',rows),('Payments.csv',events)]})
    print('Daily',stable(HERE/'Daily.json',encode(packet)),packet['daily_marks'],'day marks')

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'Python 3.12 -I -B -S')
    main()
