"""Accounting and dated diagnostics. Never reuse a later cash amount at an earlier endpoint."""
from collections import defaultdict
from fractions import Fraction
from itertools import groupby
from market import (require,DOLLAR,START,TARGET,CENT,NAMES,DAY,WINDOWS,bounds,screen)
from engine import Book

def by_month(d):return d.isoformat()[:7]

def draw(values):
    high=balance=START
    peak_date=None
    pct=Fraction(0)
    dollar=0
    i,j=None,None
    for day,amount in values:
        if amount>high:
            high,peak_date=amount,day
        dollar=max(dollar,high-amount)
        share=Fraction(high-amount,high)
        if share>pct:
            i,j,pct=peak_date,day,share
    return dict(dollar=dollar,pct_n=pct.numerator,pct_d=pct.denominator,
                peak=str(i or 'start'),trough=str(j or 'none'))

def month_rows(book):
    sales=defaultdict(list)
    for t in book.sales:sales[by_month(t.sold)].append(t)
    rows=[]
    paid=0
    prior=START
    old_mark=START
    for m,group in groupby(book.days,key=lambda r:by_month(r.day)):
        days=list(group)
        final=days[-1]
        cash,settled,marked=final.cash,final.settled,final.marked
        tx=sales[m]
        fee=sum(t.cost for t in tx)
        net=sum(t.net for t in tx)
        monthpaid=sum(r.paid for r in days)
        require(settled+monthpaid==prior+net,'settled month')
        require(monthpaid==final.paid and monthpaid<=TARGET,'distribution')
        paid+=monthpaid
        rows.append(dict(case=book.case,month=m,net=net,cost=fee,sales=len(tx),
            ordinary=sum(t.reason!='final'for t in tx),stops=sum(t.reason in ('gap','stop')for t in tx),
            cash=cash,debit=final.open_debit,settled=settled,paid=monthpaid,all_paid=paid,marked=marked,
            marked_net=marked+monthpaid-old_mark,held=final.held))
        prior=settled
        old_mark=marked
    require(sum(t['net']for t in rows)==book.accum and sum(t['marked_net']for t in rows)==book.accum,'account profit')
    return rows

def cuts(rows):
    for kind,a,b in [('year',0,12),('next4',12,16),('first16',0,16),('beyond',16,len(rows)),('total',0,len(rows))]:
        q=rows[a:b]
        first=q[0]
        last=q[-1]
        net=sum(r['net']for r in q)
        high=max(q,key=lambda r:r['net'])
        low=min(q,key=lambda r:r['net'])
        yield dict(case=first['case'],period=kind,first=first['month'],last=last['month'],months=len(q),
                   net=net,goal=TARGET*len(q),gap=net-TARGET*len(q),
                   up=sum(r['net']>0 for r in q),down=sum(r['net']<0 for r in q),
                   hit=sum(r['net']>=TARGET for r in q),paid_full=sum(r['paid']==TARGET for r in q),
                   paid=sum(r['paid']for r in q),best=high['month'],best_net=high['net'],
                   worst=low['month'],worst_net=low['net'],cash=last['cash'],settled=last['settled'],
                   marked=last['marked'],marked_net=sum(r['marked_net']for r in q),
                   cost=sum(r['cost']for r in q),sales=sum(r['sales']for r in q),
                   ordinary=sum(r['ordinary']for r in q),stops=sum(r['stops']for r in q))

def risk(book):
    closed=[]
    marked=[]
    paid=0
    for row in book.days:
        paid+=row.paid
        closed.append((row.day,row.settled+paid))
        marked.append((row.day,row.marked+paid))
    top=max(book.sales,key=lambda x:x.net)
    bottom=min(book.sales,key=lambda x:x.net)
    result=dict(case=book.case,high_settled=max((START,*[b for _,b in closed])),
                high_marked=max((START,*[b for _,b in marked])),max_positions=max(len(q.held.split())for q in book.days),
                worst_net=bottom.net,worst_name=bottom.name,worst_day=bottom.sold,
                best_net=top.net,best_name=top.name,best_day=top.sold,
                gaps=sum(r.reason=='gap'for r in book.sales),
                loss_gt_15pct=sum(r.net*100< -15*r.debit for r in book.sales),
                min_ticket=min(r.debit for r in book.sales),max_ticket=max(r.debit for r in book.sales))
    for kind,series in [('settled',closed),('marked',marked)]:
        result.update((kind+'_'+k,v)for k,v in draw(series).items())
    return result

def contributions(book):
    for n in NAMES:
        tx=[t for t in book.sales if t.name==n]
        yield dict(case=book.case,name=n,sales=len(tx),cost=sum(t.cost for t in tx),
                   wins=sum(t.net>0 for t in tx),profit=sum(t.net for t in tx))

def limits(day,window,ob):
    _,group,certain=screen(ob)
    count,targets=bounds(ob)
    return dict(window=window,day=day,certain=int(certain),groups=count,choices=len(targets),
                possible='|'.join(' '.join(t)if t else '(cash)'for t in targets),
                lower_top_six=' '.join(group),
                gap_n=min(ob.lower[n]for n in group)-max(ob.upper[n]for n in NAMES if n not in group))

def validate_paths(books,stages):
    reports=[]
    for window in WINDOWS:
        for bp in (20,50):
            key=window+'/'+str(bp)+'/'
            q={n:books[key+n]for n in ('liquid','matched','all','mid','hold','skip','drop','low','pay')}
            def path_hit(mode):
                return all(t['gap']>=0 for t in stages[key+mode])
            main=q['liquid']
            bench=main.accum
            require(all(len(books[key+n].days)==len(main.days)for n in q),'calendar drift')
            tests=dict(sales=main.summary.ordinary>=100,positive=bench>0,
                       matched=bench>q['matched'].accum,all_names=bench>q['all'].accum,passive=bench>q['hold'].accum,
                       monthly_target=path_hit('liquid'),skip=path_hit('skip'),drop=path_hit('drop'),low=path_hit('low'))
            income=all(t['paid_full']==t['months']for t in stages[key+'pay']) and q['pay'].funds>=START
            reports.append(dict(case=key+'liquid',**tests,research_pass=all(tests.values()),
                                full_pay=income,income_pass=all(tests.values())and income))
    return reports
