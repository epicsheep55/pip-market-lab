"""Conditional annual order calendar. No network or fresh observations."""
from decimal import Decimal as D, getcontext
from itertools import product
import csv
import sys
from locks import ROOT, OLD, STEP, verify, upstream, fixed, js

upstream()
sys.path.insert(0,str(OLD))
# Reuse the earlier lead's sealed validation and timing primitives.
from replay import (read, check_inputs, tests, collect, size, output, amount, CHARGES,
                    BILL, START, EPS, YEARS, FLOOR, ZERO, ONE, require)
getcontext().prec = 66

def rows(path):
    with path.open(encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))

def close(a,b,why,eps=EPS):
    require(abs(a-b)<eps, why)

def prepare():
    calendar=[r['Date'] for r in read('../../multi_asset/Adjusted.csv')]
    register=[r for r in read('../december_three/Register.csv') if int(r['rank'])<=3]
    raw=(calendar,register,read('Factors.csv'),read('Yields.csv'),read('cash_dates/Action.csv'),
         read('cash_dates/Coverage.csv'),read('Sources.csv'))
    days,names,factors,events=check_inputs(*raw)
    index={d:i for i,d in enumerate(calendar)}
    settlement={}
    for year in YEARS:
        for d in days[year][1:]:
            count=1+int(d<'2024-05-28')+int(d<'2017-09-05')
            settlement[d]=calendar[index[d]+count]
    resets={r['sale']:r['settlement'] for r in read('Settlement.csv')
            if (r['omit'],r['cost'],r['policy'])==('none','standard','keep')}
    require(resets=={days[y][12]:settlement[days[y][12]] for y in YEARS},'settlements changed')
    for day,release in resets.items():
        y=int(day[:4])
        stop=days[y+1][1] if y<2025 else '2026-01-31'
        require(day<release<stop and int(release[:4])==y+1,'January reset date')
    return (days,names,factors,events,settlement), tests(raw)+synthetic()

def allocate(budget,active,jan,rate,basket):
    hold=min(2+int(jan),int((budget+EPS)//BILL))*BILL if active else ZERO
    slot=(budget-hold)/3
    purchase=(slot-ONE)/(ONE+rate)
    n=len(basket) if purchase>=FLOOR else 0
    if not n:
        purchase=ZERO
    fees=n*(ONE+rate*purchase)
    free=budget-slot*n
    if abs(free)<EPS:
        free=ZERO
    close(budget,free+fees+n*purchase,'entry reconciliation')
    require(free>=hold-EPS,'reserve invaded')
    return free,hold,purchase,fees

def synthetic():
    rate=CHARGES['standard']
    basket=['x','y','z']
    free,held,unit,fees=allocate(D(24000),True,True,rate,basket)
    require(free==held==12000 and free-BILL==2*BILL,'January reserve')
    require(allocate(D(24000),True,False,rate,basket)[0]==8000,'December reserve')
    require(allocate(D(12070),True,True,rate,basket)[0]==12070,'tiny purchase blocked')
    require(allocate(D(24000),True,True,rate,basket[:2])[0]==16000,'idle slot')
    require(allocate(D(24000),False,True,rate,basket)[0]==0,'no premature reserve')
    require(allocate(D(7900),True,True,rate,basket)[1]==4000,'only whole bills')
    p=[('2021-01-01',D(33)),('2021-01-04',D(45)),('2021-01-05',D(10))]
    now,p=collect(p,'2021-01-04')
    require(now==33 and collect(p,'2021-01-31')[0]==55,'allocation exclusion')
    return 7

def summarize(key,start,end,history,release,claims):
    pre=history[(start-2016)*12-1]['net']
    due=[r for r in history if r['spending']]
    last=due[-1]
    require(len(due)==(end-start+1)*12 and last['day'].startswith(f'{end}-12'),'deadline count')
    miss=[r for r in due if not r['paid']]
    paid=int(sum(r['paid'] for r in due))
    require(paid==4000*(len(due)-len(miss)),'bill amount')
    low=min(due,key=lambda r:round(r['cash_before_bill'],14))
    trough=min(due,key=lambda r:round(r['net'],14))
    gain=last['net']+paid-pre
    close(gain,sum(r['gain'] for r in due),'spending bridge')
    close(START+sum(r['gain'] for r in history),last['net']+paid,'lifetime bridge')
    available,pending=collect(claims,release)
    settle_cash=last['cash']+last['due']+available
    later=sum((v for d,v in pending),ZERO)
    close(settle_cash+later,last['net'],'final release')
    restored=last['net']+EPS>=pre
    earned=max(ZERO,min(gain,D(paid)))
    return dict(case=key, end_year=end, deadline_count=len(due), bills=paid//4000, paid=paid,
                first_missed=miss[0]['day'] if miss else None, misses=len(miss),
                first_shortfall=amount(BILL-miss[0]['cash_before_bill']) if miss else None,
                min_available=amount(low['cash_before_bill']), min_day=low['day'],
                savings=amount(pre), lowest_net=amount(trough['net']), lowest_day=trough['day'],
                months_below_savings=sum(r['net']+EPS<pre for r in due),
                net_earned_during_spending=amount(gain), from_earnings=amount(earned),
                from_capital=amount(paid-earned), separate_loss=amount(max(ZERO,-gain)),
                end=amount(last['net']), closing_cash=amount(last['cash']),
                pending_sales=amount(last['due']), final_claims=amount(last['claims']),
                settlement_date=release, cash_at_settlement=amount(settle_cash), claims_after_settlement=amount(later),
                savings_change=amount(last['net']-pre), savings_restored=restored,
                all_paid_and_restored=restored and not miss, fees=amount(sum(r['fees'] for r in history)),
                losing_months=sum(r['gain']<0 for r in due),
                gain_months_at_least_bill=sum(r['gain']>=BILL for r in due),
                worst_gain=amount(min(r['gain'] for r in due)),
                partial_tickets=sum(r['sales'] for r in history if 0<r['fraction_sold']<1),
                full_exit_tickets=sum(r['sales'] for r in history if r['fraction_sold']==1),
                partial_below_25=sum(r['partial_below_25'] for r in history),
                remainder_below_25=sum(r['remainder_below_25'] for r in history))

def run(data,start,omit,cost,mode):
    days,names,factors,events,settles=data
    key=f'{start}/{omit}/{cost}/{mode}'
    rate=CHARGES[cost]
    cash=last=START
    due=ZERO
    outstanding=[]
    history,orders,resets,results=[],[],[],[]
    pending_date=''
    for y in YEARS:
        dates=days[y]
        jan=mode[int(y>=2022)]=='J'
        active=y>=start
        allocation=settles[dates[0]] if jan and y>2016 else dates[0]
        execution=dates[int(jan)]
        require(allocation<=execution,'late allocation')
        if jan:
            require(allocation<execution and (not pending_date or pending_date==allocation),'unsettled purchase')
        early,outstanding=collect(outstanding,allocation)
        require(jan or not early,'premature dividend')
        budget=cash+due+early
        waiting=sum((v for _,v in outstanding),ZERO)
        close(budget+waiting,last,'reset reconciliation')
        eligible=[k for k in names[y] if k!=omit]
        free,reserved,notional,buy_fee=allocate(budget,active,jan,rate,eligible)
        # Denominators change per issuer at the January close, after dollars are committed.
        units={k:notional/factors[y,k,int(jan)] for k in eligible if notional}
        resets.append(dict(case=key,year=y,convention='J' if jan else 'D',allocation=allocation,
                           execution=execution,previous_cash=cash,previous_sale=due,previous_settlement=pending_date,
                           eligible_dividend=early,unpaid_claims=waiting,budget=budget,reserved=reserved,
                           bought=len(units),notional_per_name=notional,entry_fees=buy_fee,
                           uncommitted_cash=free))
        cash,due=free,ZERO
        for m in range(1,13):
            day=dates[m]
            require(not pending_date or pending_date<day,'funds not settled before deadline')
            cash+=due
            pending_date,due='',ZERO
            if not (jan and m==1):
                for k,pay,entitlement in events[y,m]:
                    if k in units:
                        outstanding.append((pay,units[k]*entitlement))
            incoming,outstanding=collect(outstanding,day)
            claims=sum((v for _,v in outstanding),ZERO)
            cash+=incoming
            before=cash
            payment=BILL if active and before+EPS>=BILL else ZERO
            cash-=payment
            if abs(cash)<EPS:
                cash=ZERO
            require(cash>=0,'unfunded payment')
            # Fix the quantity before consulting the sale mark.
            frac,need,mark=ZERO,ZERO,''
            if m==12 and units:
                frac=ONE
            elif active and m>int(jan) and units and 2*BILL>cash+EPS:
                mark=dates[m-1]
                need=2*BILL-cash
                frac=size([u*factors[y,k,m-1] for k,u in units.items()],need,rate)
            locked={k:u*frac for k,u in units.items()} if frac else {}
            gross_before=sum((u*factors[y,k,m] for k,u in units.items()),ZERO)
            fee=ZERO
            small=remnant=0
            if locked:
                require(not (jan and m==1) and 0<frac<=1,'invalid reduction')
                pending_date=settles[day]
                require(day<pending_date and (m==12 or pending_date<dates[m+1]),'invalid settlement')
                for k,q in locked.items():
                    value=q*factors[y,k,m]
                    charge=ONE+rate*value
                    left=units[k]-q
                    require(value>charge and left>=0 and q>0,'invalid proceeds')
                    if frac<ONE:
                        small+=value<FLOOR
                        remnant+=left*factors[y,k,m]<FLOOR
                    orders.append(dict(case=key,day=day,ticker=k,sizing_mark=mark,units_before=str(units[k]),
                                       units_sold=str(q),fraction_sold=str(frac),units_left=str(left),
                                       gross=value,fee=charge,net=value-charge,settlement=pending_date))
                    if left:
                        units[k]=left
                    else:
                        del units[k]
                    fee+=charge
                    due+=value-charge
            gross=sum((u*factors[y,k,m] for k,u in units.items()),ZERO)
            exit_fee=len(units)+rate*gross
            net=cash+claims+due+gross-exit_fee
            if jan and m==1:
                close(gross,notional*len(units),'unearned January return')
                close(net+payment,last-buy_fee-exit_fee,'January economics')
            close(net,before-payment+claims+gross_before-fee-exit_fee,'month reconciliation')
            require(net>=0 and (m!=12 or not units),'invalid net')
            history.append(dict(case=key,day=day,spending=int(active),reserve=reserved if m==1 else '',
                                cash_before_bill=before,paid=payment,cash=cash,claims=claims,
                                dividends=incoming+(early if m==1 else ZERO),sizing_mark=mark,planned_need=need,
                                fraction_sold=frac,sales=len(locked),due=due,settlement=pending_date,
                                gross_holding=gross,reserved_exit_fee=exit_fee,fees=fee+(buy_fee if m==1 else ZERO),
                                net=net,gain=net+payment-last,partial_below_25=small,remainder_below_25=remnant))
            last=net
        if y==2025 or (start==2021 and y==2024):
            # Value the cutoff before continuation. The snapshot does not modify any ledger.
            results.append(summarize(key,start,y,history,settles[dates[12]],outstanding))
    return results,history,orders,resets

def reconcile(history,results):
    originals={(r['case'],r['day']):r for r in rows(OLD/'Months.csv') if r['case'].endswith('/two_lag')}
    previous={r['case']:r for r in rows(OLD/'Cases.csv') if r['case'].endswith('/two_lag')}
    operator={(r['omit'],r['cost'],r['date']):r for r in rows(STEP/'Months.csv') if r['mode']=='reinvest'}
    ref_j=ref_d=case_fields=0
    for r in history:
        start,omit,cost,mode=r['case'].split('/')
        day=r['day']
        if mode=='DD':
            key=f'{start}/{omit}/{cost}/two_lag'
            ref=originals.pop((key,day))
            for k,v in ref.items():
                if k=='case':
                    continue
                if k in ['day','sizing_mark','settlement'] or v=='':
                    require(r[k]==v,'original date '+k)
                else:
                    close(D(v),r[k],'original '+k,D('1e-13'))
            ref_d+=1
        if mode=='JJ' and not r['spending']:
            ref=operator[omit,cost,day]
            fields={'net':'net','gain':'gain','growth_cash':'cash','awaiting_sale':'due','awaiting_dividend':'claims',
                    'dividend_paid':'dividends','fee':'fees'}
            for k,j in fields.items():
                close(D(ref[k]),r[j],'operator '+k,D('1e-8'))
            close(D(ref['liquidate']),r['gross_holding']-r['reserved_exit_fee'],'operator shares',D('1e-8'))
            ref_j+=1
    require(not originals and ref_d==960 and ref_j==528,'calendar check count')
    for r in results:
        if r['end_year']!=2025 or not r['case'].endswith('/DD'):
            continue
        ref=previous.pop(r['case'][:-2]+'two_lag')
        for k in set(ref)&set(r)-{'case','min_day'}:
            require(('' if r[k] is None else str(r[k]))==ref[k],'original endpoint '+k)
            case_fields+=1
    require(not previous,'unreconciled endpoint')
    return {'DD_original_months':ref_d,'DD_original_case_fields':case_fields,'JJ_reinvest_months_including_overlap':ref_j}

def main():
    verify()
    data,tests_passed=prepare()
    cases,months,orders,resets=[],[],[],[]
    for start,omit,cost,mode in product([2021,2022],('none','AMD'),CHARGES,('DD','JJ','DJ','JD')):
        if start==2021 and mode in ('DJ','JD'):
            continue
        summaries,ledger,tickets,allocations=run(data,start,omit,cost,mode)
        cases.extend(summaries)
        months.extend(ledger)
        orders.extend(tickets)
        resets.extend(allocations)
    require(len(cases)==32 and len(months)==2880 and len(resets)==240,'path count')
    checks=reconcile(months,cases)
    checks.update(synthetic_tests=tests_passed,paths=len(resets)//10,months=len(months),
                  cases=len(cases),reductions=len(orders),allocations=len(resets))
    produced={'Results.json':js(dict(checks=checks,cases=cases)),'Cases.csv':output(cases),
              'Months.csv':output(months),'Reductions.csv':output(orders),'Allocations.csv':output(resets)}
    verify()
    for k,v in produced.items():
        fixed(k,v)
    print(checks)

if __name__=='__main__':
    main()
