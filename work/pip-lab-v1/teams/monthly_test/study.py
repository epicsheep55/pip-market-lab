"""Frozen PIP-130 price-and-cash reconstruction and separate adjusted archive check."""
from pathlib import Path
import json, sys, statistics, datetime as dt
from decimal import Decimal as D
from itertools import product
from collections import defaultdict
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from inputs import local, check, rows, sha, save, verify
assert sys.version_info[:2]==(3,12) and __debug__
rates={'standard':D('.0005'),'high':D('.0020')}
cap=D(40000); bill=D(4000); minimum=D(25); eps=D('1e-24')
def fmt(v,n=9):return f'{v:.{n}f}' if isinstance(v,D) else v
def emit(name,r):
    dest=P/name
    data=(json.dumps(r,default=str,indent=2,ensure_ascii=False)+'\n').encode()
    if dest.exists():check(dest.read_bytes()==data,'different '+name)
    else:dest.write_bytes(data)
def lock():
    verify('Freeze.json')
    files=['inputs.py','study.py','Factors.csv','Yields.csv','Sources.csv','cash_dates/Coverage.csv','Freeze.json']
    emit('Calculation.json',{'locked_utc':dt.datetime.now(dt.UTC).isoformat(),'files':{f:sha((P/f).read_bytes()) for f in files}})
def settlement(day,dates,ix):
    lag=3 if day<'2017-09-05' else 2 if day<'2024-05-28' else 1
    return dates[ix[day]+lag]
def clean(reg,ends,arch,factors,payouts,issuer):
    primary=defaultdict(dict); entitlement=defaultdict(list)
    for r in factors:
        key=r['year'],r['ticker']; n=int(r['month'])
        check(key in ends and 0<=n<=12 and r['day']==ends[key][n] and n not in primary[key],'out of roster, duplicate, or wrong date')
        v=D(r['price_factor'])
        check(v.is_finite() and v>0 and (n!=0 or v==1),'factor invalid')
        if r['source']=='dated archive':check(key in arch and arch[key][n]==v,'local ratio')
        else:check(r['source']=='month labels','provenance')
        primary[key][n]=v
    check(set(primary)==set(ends) and all(len(series)==13 for series in primary.values()),'incomplete factors')
    akey=lambda x:(x['year'],x['ticker'],x['ex_date'],x['pay_date'])
    due={akey(x):D(x['cash_per_share']) for x in issuer if D(x['cash_per_share'])>0}
    check(len(payouts)==len(due)==62 and set(map(akey,payouts))==set(due),'entitlements differ')
    base={}
    for r in payouts:
        y,k,ex,pay=akey(r)
        check(ends[y,k][0]<ex<=ends[y,k][-1] and ex<=pay,'cash date')
        amount=D(r['yield_on_entry'])
        check(amount>0 and amount.is_finite(),'invalid yield')
        splits=[int(z['split_factor']) for z in issuer if z['year']==y and z['ticker']==k and z['ex_date']<=ex]
        entry=due[akey(r)]/amount
        for n in splits:entry*=n
        check(abs(base.setdefault((y,k),entry)-entry)<eps and abs(entry*100-round(entry*100))<eps,'inconsistent basis')
        for m,v in primary[y,k].items():
            initial=entry*v
            for z in issuer:
                if z['year']==y and z['ticker']==k and z['ex_date']<=ends[y,k][m]:initial/=int(z['split_factor'])
            check(abs(initial*100-round(initial*100))<eps,'inconsistent nominal per-share units')
        entitlement[y,int(ex[5:7])].append((k,pay,amount))
    check(len(base)==17,'cash issuers')
    return primary,entitlement
def tests(reg,ends,arch,factors,payouts,actions):
    for f,q in [(factors[:-1],payouts),(factors+[factors[0]],payouts),
        ([dict(factors[0],day='2015-12-30')]+factors[1:],payouts),
        ([dict(factors[0],price_factor='-1')]+factors[1:],payouts),
        (factors,payouts[1:]),(factors,[dict(payouts[0],pay_date='2016-05-01')]+payouts[1:])]:
        try:clean(reg,ends,arch,f,q,actions)
        except ValueError:continue
        raise AssertionError('failed perturbation')
def summary(net,gain,day,initial=cap):
    balances=[initial]+net
    worst=min(range(len(gain)),key=gain.__getitem__)
    a,b=min(((a,b) for b in range(1,len(balances)) for a in range(0,b) if balances[a]>0),key=lambda ab:balances[ab[1]]/balances[ab[0]])
    return {'n':len(net),'end':fmt(net[-1],2),'average':fmt(sum(gain)/len(gain),2),
        'positive':sum(g>0 for g in gain),'losses':sum(g<0 for g in gain),'hits':sum(g>=bill for g in gain),
        'worst':fmt(gain[worst],2),'worst_day':day[worst],'drawdown_pct':fmt(100*(1-balances[b]/balances[a]),3),
        'drawdown_usd':fmt(balances[a]-balances[b],2),'peak':day[a-1] if a else 'opening','trough':day[b-1],
        'sd_monthly_pct':fmt(statistics.stdev((net[i]/balances[i]-1)*100 for i in range(len(net))),3)}
def archived(reg,ends,arch):
    out=[]; result={}
    for year in sorted({r['year'] for r in reg}):
        basket=[key for key in ends if key[0]==year]
        if not all(k in arch for k in basket):continue
        for cost,rate in rates.items():
            initial=(cap/3-1)/(1+rate)
            months=ends[basket[0]][1:]
            mark=[sum(initial*arch[k][i]*(1-rate)-1 for k in basket) for i in range(1,13)]
            delta=[x-y for x,y in zip(mark,[cap]+mark[:-1],strict=True)]
            out.extend([[year,cost,d,fmt(v),fmt(g)] for d,v,g in zip(months,mark,delta,strict=True)])
            result[year,cost]=summary(mark,delta,months)
    save('Dated.csv','year cost day net gain',out)
    return {'/'.join(key):r for key,r in result.items()}
def compare(reg,arch,primary,entitlement):
    s={(r['year'],r['ticker']):r for r in rows('Sources.csv')}
    data=[]
    for r in reg:
        y,k=r['year'],r['ticker']; key=y,k
        dividends=sum((p for m in range(1,13) for name,pay,p in entitlement[y,m] if name==k),D(0))
        p=(primary[key][12]-1)*100
        adjusted=D(s[key]['adjusted_pct'])
        lo,hi=D(r['low_pct'])-D('.25'),D(r['high_pct'])+D('.25')
        flag=D(s[key]['max_pct'])<lo or D(s[key]['min_pct'])>hi
        localp=(arch[key][-1]-1)*100 if key in arch else ''
        diff=localp-adjusted if key in arch else ''
        data.append([y,k,int(key in arch),r['pct'],fmt(p),fmt(dividends*100),fmt(p+dividends*100),fmt(adjusted),fmt(lo),fmt(hi),int(flag),fmt(localp),fmt(diff)])
    save('Reconcile.csv','year ticker dated original_pct price_pct yield_pct price_plus_cash_pct alternate_adjusted_pct permitted_low permitted_high outside_after_rounding archive_adjusted_pct archive_minus_alternate_pp',data)
    return [f'{r[0]} {r[1]}' for r in data if r[10]]
def run():
    verify('Calculation.json')
    reg,ends,arch=local()
    dates=[r['Date'] for r in rows('../../multi_asset/Adjusted.csv')]
    ix={d:i for i,d in enumerate(dates)}
    factors,payouts,actions=rows('Factors.csv'),rows('Yields.csv'),rows('cash_dates/Action.csv')
    tests(reg,ends,arch,factors,payouts,actions)
    primary,entitlement=clean(reg,ends,arch,factors,payouts,actions)
    result=dict(adjusted_exceptions=compare(reg,arch,primary,entitlement),dated=archived(reg,ends,arch))
    ledger=[]; annual=[]; schedules=[]
    for omitted,cost,policy in product(['none','AMD'],rates,['keep','annual','monthly']):
        rate=rates[cost]
        path=(omitted,cost,policy); cash=cap; net=cap; pending=[]; due=D(0); total_fees=D(0)
        total_paid=completed=partial=0; first=None; values=[]; changes=[]; monthdays=[]; proceeds_date=''
        for year in range(2016,2026):
            y=str(year)
            names=[k for yr,k in ends if y==yr]
            year_days=ends[y,names[0]]
            begin=net
            check(abs(cash+due+sum(x for d,x in pending)-net)<eps,'December reconciliation')
            cash+=due; due=D(0)
            spending=year>=2021 and policy!='keep'
            count=0 if not spending else 12 if policy=='annual' else 1
            reserved=min(count,int((cash+eps)//bill))*bill
            allocation=(cash-reserved)/3
            purchases=(allocation-1)/(1+rate)
            units={k:purchases for k in names if k!=omitted and purchases>=minimum}
            cash-=allocation*len(units)
            fees=(1+rate*purchases)*len(units)
            total_fees+=fees
            annualpaid=0
            check(cash>=reserved-eps,'budget')
            if abs(cash)<eps:cash=D(0)
            for m in range(1,13):
                d=year_days[m]
                check(not proceeds_date or proceeds_date<d,'settlement before bill')
                cash+=due; due=D(0)
                for symbol,pay,yld in entitlement[y,m]:
                    if symbol in units:pending.append((pay,units[symbol]*yld))
                incoming=sum((amount for pay,amount in pending if pay<d),D(0))
                cash+=incoming
                pending=[(pay,amount) for pay,amount in pending if pay>=d]
                claims=sum((x for pay,x in pending),D(0))
                before=cash
                payment=bill if spending and cash+eps>=bill else D(0)
                if spending and not payment and not first:first=d
                cash-=payment
                total_paid+=payment; annualpaid+=payment
                if abs(cash)<eps:cash=D(0)
                check(cash>=0,'invalid payment')
                marked={k:u*primary[y,k][m] for k,u in units.items()}
                gross=sum(marked.values(),D(0)); n=len(units)
                sale=D(0); sale_fee=D(0); tickets=0
                proceeds_date=''; fraction=D(0)
                if n and m==12:fraction=D(1)
                elif n and spending and policy=='monthly' and cash<bill-eps:
                    fraction=min(D(1),(bill-cash+n)/((1-rate)*gross))
                    if any(min(v*fraction,v*(1-fraction))<minimum for v in marked.values()):fraction=D(1)
                if fraction:
                    tickets=n
                    sale=gross*fraction; sale_fee=tickets+sale*rate
                    due=sale-sale_fee
                    check(due>0,'sale too small')
                    total_fees+=sale_fee
                    proceeds_date=settlement(d,dates,ix)
                    check(d<proceeds_date and (m==12 or proceeds_date<year_days[m+1]),'sale settlement')
                    schedules.append([*path,d,proceeds_date,tickets,fmt(sale),fmt(sale_fee),fmt(due),int(fraction==1)])
                    if fraction==1:units.clear();completed+=tickets
                    else:
                        for k in units:units[k]*=(1-fraction)
                        partial+=tickets
                        check(abs(cash+due-bill)<eps,'net funding')
                previous=net
                stake=sum((u*primary[y,k][m] for k,u in units.items()),D(0))
                closecost=stake*rate+len(units)
                net=stake-closecost+cash+due+claims
                gain=net-previous+payment
                check(abs(net-(gross+before-payment+claims-closecost-sale_fee))<eps,'post-sale balance')
                ledger.append([*path,year,m,d,fmt(payment),fmt(cash),fmt(claims),fmt(due),fmt(net),fmt(gain),fmt(fees+sale_fee),tickets,fmt(incoming),fmt(stake),fmt(closecost),proceeds_date])
                fees=D(0);values.append(net);changes.append(gain);monthdays.append(d)
            annual.append([*path,y,fmt(begin),fmt(reserved),fmt(annualpaid),fmt(net),fmt(net-begin+annualpaid),fmt(cash),fmt(due),fmt(claims)])
            if year==2020:saved=net;unpaid=claims
        check(abs(sum(changes)+cap-net-total_paid)<eps,'profit bridge')
        report={'end':fmt(net,2),'spendable_before_final_settlement':fmt(cash,2),'final_pending_sales':fmt(due,2),'final_claims':fmt(claims,2),'final_settlement':proceeds_date or None,
                'saved_2020':fmt(saved,2),'saved_claim':fmt(unpaid,2),'total_paid':int(total_paid),'bills':int(total_paid/bill),'first_miss':first,
                'gains_while_spending':fmt(net+total_paid-saved,2),'change_in_savings':fmt(net-saved,2),'net_gain':fmt(net+total_paid-cap,2),
                'fees':fmt(total_fees,2),'closures':completed,'partial_sales':partial}
        if policy=='keep':
            report['full']=summary(values,changes,monthdays)
            for a,b,label in [(0,12,'first_12'),(0,16,'first_16'),(12,120,'subsequent_108'),(0,60,'saving'),(60,120,'second_half')]:
                report[label]=summary(values[a:b],changes[a:b],monthdays[a:b],values[a-1] if a else cap)
            report['first_520k']=next((day for day,v in zip(monthdays,values,strict=True) if v>=520000),None)
            report['first_over_running_target']=next((day for index,(day,v) in enumerate(zip(monthdays,values,strict=True),1) if v>=cap+bill*index),None)
        result['/'.join(path)]=report
    save('Months.csv','omit cost policy year month day paid cash claims receivable net gain fees sales dividends gross_holding reserved_exit_fee settlement',ledger)
    save('Years.csv','omit cost policy year opening reserved paid net gain cash sales_due claims',annual)
    save('Settlement.csv','omit cost policy sale settlement tickets gross fee proceeds full_exit',schedules)
    result['idle_cash']={'bill_count':int(cap/bill),'first_miss':ends['2021','TSLA'][11],'net_gain':0,'end':0,'keep_end':int(cap)}
    emit('Summary.json',result)
    print(len(ledger),'months,',len(schedules),'sale dates,',len(annual),'annual records. Challenges',result['adjusted_exceptions'])
if __name__=='__main__':
    if sys.argv[1:]==['lock']:lock()
    else:run()
