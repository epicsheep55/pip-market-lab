"""Post-result, one-variable challenge. Control against pre-existing Months.csv."""
from pathlib import Path
import sys, datetime as dt
from decimal import Decimal as D
from itertools import product
from collections import defaultdict
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from study import verify,save,rows,sha,emit,check,fmt,settlement,cap,bill,eps,rates
if sys.argv[1:]==['lock']:
    verify('Calculation.json')
    names=['Calculation.json','Timing.md','timing.py','Months.csv','Summary.json']
    emit('TimingLock.json',dict(locked_utc=dt.datetime.now(dt.UTC).isoformat(),files={p:sha((P/p).read_bytes()) for p in names}))
    sys.exit()
for lock in ['TimingLock.json','Calculation.json','Freeze.json']:verify(lock)
calendar=[r['Date'] for r in rows('../../multi_asset/Adjusted.csv')]
ix={d:i for i,d in enumerate(calendar)}
factors=defaultdict(dict); days={}
for r in rows('Factors.csv'):
    y,m=int(r['year']),int(r['month'])
    factors[y,m][r['ticker']]=D(r['price_factor'])
    days[y,m]=r['day']
payouts=defaultdict(list)
for r in rows('Yields.csv'):
    payouts[int(r['year']),int(r['ex_date'][5:7])].append((r['ticker'],r['pay_date'],D(r['yield_on_entry'])))
original={(r['cost'],r['day']):r for r in rows('Months.csv') if r['policy']=='monthly' and r['omit']=='none'}
table=[]; results={}
for mode,cost in product(['current','previous'],rates):
    rate=rates[cost]
    total=D(0); paid_cash=cap; owed=D(0); pending=defaultdict(D)
    missed=[]; short=0; small=0; partial=0; fees=D(0); prior_due=''
    for y in range(2016,2026):
        budget=paid_cash+owed
        available=(budget-bill if y>=2021 and budget>=bill else budget)
        unit=max(D(0),(available/3-1)/(1+rate))
        if unit<25:unit=D(0)
        buy_fee=3*(1+unit*rate) if unit else D(0)
        paid_cash=budget-3*unit-buy_fee
        fees+=buy_fee
        owed=D(0)
        if abs(paid_cash)<eps:paid_cash=D(0)
        for m in range(1,13):
            d=days[y,m]
            check(not prior_due or prior_due<d,'delayed settlement')
            paid_cash+=owed; owed=D(0)
            for k,pay,amount in payouts[y,m]:
                pending[pay]+=unit*amount
            for pay in list(pending):
                if pay<d:paid_cash+=pending.pop(pay)
            before=paid_cash
            if y>=2021 and paid_cash>=bill-eps:
                paid_cash-=bill; paid=bill
            else:
                paid=D(0)
                if y>=2021:missed.append(dict(day=d,shortfall=fmt(bill-paid_cash,2)))
            total+=paid
            if abs(paid_cash)<eps:paid_cash=D(0)
            check(paid_cash>=0,'negative cash')
            sizing_month=m if mode=='current' else m-1
            planned=[unit*r for r in factors[y,sizing_month].values()]
            frac=D(0)
            if unit and m==12:frac=D(1)
            elif unit and y>=2021 and paid_cash<bill-eps:
                frac=(bill-paid_cash+3)/(sum(planned)*(1-rate))
                if any(min(frac*value,(1-frac)*value)<25 for value in planned):frac=D(1)
            check(0<=frac<=1,'sale exceeds holdings')
            realized=[unit*r for r in factors[y,m].values()]
            prior_due=''
            if frac:
                sale_fee=3+rate*frac*sum(realized)
                fees+=sale_fee
                owed=sum(realized)*frac-sale_fee
                check(owed>0,'sale too small')
                prior_due=settlement(d,calendar,ix)
                if frac<1:
                    partial+=3
                    small+=sum(frac*val<25 for val in realized)
                    short+=paid_cash+owed<bill-eps
            unit*=1-frac
            holding=sum(factors[y,m].values())*unit*(1-rate)-3 if unit else D(0)
            claims=sum(pending.values(),D(0))
            net=paid_cash+owed+claims+holding
            if d=='2020-12-31':savings=net
            if mode=='current':
                ref=original[cost,d]
                for k,v in dict(net=net,paid=paid,cash=paid_cash,claims=claims,receivable=owed).items():
                    check(abs(v-D(ref[k]))<D('1e-8'),'control mismatch '+d+' '+k)
            table.append([mode,cost,d,fmt(before),fmt(paid),days[y,sizing_month] if m<12 and frac else '',fmt(frac,14),fmt(owed),prior_due,fmt(net)])
    results[mode+'/'+cost]=dict(paid=int(total),bills=int(total/bill),misses=len(missed),first_missed=missed[0] if missed else None,
            end=fmt(net,2),year_five=fmt(savings,2),net_earned_during_spending=fmt(net+total-savings,2),fees=fmt(fees,2),
            partial_sale_tickets=partial,partial_sale_tickets_below_25=small,partial_sale_batches_short=short)
save('TimingLedger.csv','quantity_at cost day cash_before_bill paid sizing_mark fraction_sold due settlement net',table)
emit('TimingResult.json',results)
print(results)
