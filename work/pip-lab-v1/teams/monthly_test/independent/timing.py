"""PIP-130, independent prior-mark sales. Equal pro-rata reductions imply one scalar per year."""
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal as D
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import review as r

def compare_scalar(prices,income,rate,lag):
    cash,settling=r.START, D(0)
    owed,book=[],[]
    residual_tickets=small_sales=0
    savings=None
    for year in r.YEARS:
        names=r.HELD[year]
        assert len(names)==3
        # Equal original entry dollars, reduced by the same fraction with each sale.
        equity=cash+settling
        keepback=r.BILL if year>=2021 and equity>=r.BILL else D(0)
        qty=((equity-keepback)/3-1)/(1+rate)
        if qty<25:
            qty=D(0)
        locked=3*(qty*(1+rate)+1) if qty else D(0)
        assert equity+r.SMALL>=locked+keepback
        cash=equity-locked
        settling=D(0)
        for month in r.MONTHS:
            day=r.DATES[year,month]
            for _sym,due,amount in income.get((year,month),[]):
                owed.append((due,amount*qty))
            cash += settling+sum(v for when,v in owed if when<day)
            settling=D(0)
            owed=[(when,v) for when,v in owed if when>=day]
            if abs(cash)<r.SMALL:
                cash=D(0)
            applied=D(0)
            shortage=D(0)
            if year>=2021:
                if cash+r.SMALL>=r.BILL:
                    cash-=r.BILL
                    applied=r.BILL
                else:
                    shortage=r.BILL-cash
            if abs(cash)<r.SMALL:
                cash=D(0)
            assert cash>=0
            order=D(0)
            if month==12:
                order=qty
            elif year>=2021 and qty and cash+r.SMALL<r.BILL:
                reference=[prices[year,s,month-lag] for s in names]
                order=(r.BILL-cash+3)/((1-rate)*sum(reference))
                if min(order,qty-order)*min(reference)<25:
                    order=qty
            assert 0<=order<=qty
            marks=[prices[year,s,month] for s in names]
            qty-=order
            if order:
                settling=order*sum(marks)*(1-rate)-3
                assert settling>0
                if qty:
                    small_sales+=sum(order*v<25 for v in marks)
                    residual_tickets+=sum(qty*v<25 for v in marks)
                if (year,month)!=(2025,12):
                    following=r.DATES[year,month+1] if month<12 else r.DATES[year+1,1]
                    assert day<r.settlement(day)<following
            net=cash+settling+sum(v for d,v in owed)+(qty*sum(marks)*(1-rate)-3 if qty else D(0))
            book.append(dict(day=day,net=net,paid=applied,short=shortage,cash=cash,
                             claims=sum((v for d,v in owed), D(0)),receivable=settling,
                             sales=3 if order else 0))
        assert not qty
        if year==2020:
            savings=net
    if lag==0:
        control=r.history(prices,income,'none',rate,'monthly')
        for a,b in zip(book,control,strict=True):
            assert a['day']==b['day']
            for key in ('net','paid','cash','claims','receivable','sales'):
                assert abs(a[key]-b[key])<r.SMALL
    misses=[x for x in book if x['short']]
    assert all(bool(x['paid'])!=bool(x['short']) for x in book[60:])
    return {'bills':60-len(misses),'misses':len(misses),'first_miss':misses[0]['day'],
            'cash_short_by':r.fmt(misses[0]['short']),'year5_savings':r.fmt(savings),
            'final':r.fmt(net),'change_since_year5':r.fmt(net-savings),
            'paid_total':str(sum(x['paid'] for x in book)),
            'small_partial_tickets':small_sales,'small_residuals':residual_tickets,
            'by_month':[{k:r.fmt(v) if isinstance(v,D) else v for k,v in x.items()} for x in book]}

if __name__=='__main__':
    r.receipt('conditional',False)
    rule=r.RUN/'Timing.md'
    assert r.fingerprint(rule)=='c63c29339917859c3a01cd013b1c84430dc7870c24904e785d380aead44042da'
    sources={p.name:r.fingerprint(p) for p in (rule,Path(__file__),r.HERE/'ConditionalLock.json')}
    lock=r.HERE/'TimingLock.json'
    if sys.argv[1:]==['freeze'] and not lock.exists():
        r.output(lock.name,{'locked_utc':datetime.now(timezone.utc).isoformat(),'hashes':sources})
    assert json.loads(lock.read_text(encoding='utf8'))['hashes']==sources
    if sys.argv[1:]==['check']:
        data=r.extract(r.rows(r.FACTORS),r.rows(r.YIELDS),r.rows(r.ACTIONS))
        evidence={}
        for level,fee in r.RATES.items():
            for lag in (0,1):
                name=level+('/prior' if lag else '/current')
                evidence[name]=compare_scalar(*data,fee,lag)
                print(name,{k:v for k,v in evidence[name].items() if k!='by_month'})
        r.output('Timing.json',evidence)
