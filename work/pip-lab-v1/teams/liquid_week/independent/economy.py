"""Reconcile each UTC day with the independent purchase and sale ledger."""
from collections import Counter
from fractions import Fraction as Q
from itertools import groupby
from archive import check,D
from replay import INITIAL,M,pack

def draw(path):
    top=INITIAL
    peak='start'
    amount=0
    worst=('start','start')
    ratio=Q(0)
    for dt,value in path:
        if value>top:
            top,peak=value,dt
        if top-value>amount:
            worst=peak,dt
            amount=top-value
        ratio=max(ratio,Q(top-value,top))
    return amount,str(worst[0]),str(worst[1]),str(ratio)

def analyze(books):
    monthly=[]
    attr=[]
    outcomes={}
    for b in books:
        net=Counter()
        bydate=Counter()
        values=Counter()
        tally=Counter()
        debited=Counter()
        credited=Counter()
        for sale in b.sales:
            net[sale.ticker]+=sale.pnl
            bydate[sale.sold]+=sale.pnl
            credited[sale.sold]+=sale.credit
            tally[sale.sold]+=1
        for dt,ticker,amount in b.buys:
            debited[dt]+=amount
        for c in sorted(net):
            attr.append((b.key,c,net[c]))
        groups=groupby(b.history,key=lambda row:str(row[1])[:7])
        settled_path=[]
        marked_path=[]
        lookup=[]
        cash=INITIAL
        paid=0
        cum=0
        count=0
        for month,days in groups:
            skipped=0
            pnl=0
            payments=0
            n=0
            for case,dt,remaining,locked,mark,payment,names in days:
                cum+=bydate[dt]
                pnl+=bydate[dt]
                paid+=payment
                payments+=payment
                n+=tally[dt]
                cash+=credited[dt]-debited[dt]-payment
                check(cash==remaining,'daily cash mismatch')
                check(remaining+locked+paid==INITIAL+cum,'daily settlement mismatch')
                settled_path.append((dt,cash+locked+paid))
                marked_path.append((dt,mark+paid))
            count+=n
            lookup.append((month,pnl,payments,n))
            monthly.append((b.key,month,pnl,payments,n,cash,locked,mark,paid,cum))
        check(count==len(b.sales),'sale count')
        check(paid==b.outside,'payout')
        check(cum==sum(net.values()),'monthly earnings')
        check(len(lookup)==(48 if b.key.startswith('early') else 35),'months')
        pieces={}
        for name,span in [('start12',lookup[:12]),('next4',lookup[12:16]),('start16',lookup[:16]),('remaining',lookup[16:]),('full',lookup)]:
            total=sum(item[1] for item in span)
            pieces[name]=dict(months=len(span),net=total,paid=sum(item[2] for item in span),
                at_target=sum(item[1]>=4000*M for item in span),sales=sum(item[3] for item in span),
                payout_months=sum(item[2]==4000*M for item in span),
                loss_months=sum(item[1]<0 for item in span),
                best=max(span,key=lambda item:item[1]),worst=min(span,key=lambda item:item[1]),
                vs_goal=total-len(span)*4000*M)
        outcomes[b.key]=dict(periods=pieces,closed_draw=draw(settled_path),
            marked_draw=draw(marked_path),top_asset=min(net.items(),key=lambda i:(-i[1],i[0])),
            best_sale=max(r.pnl for r in b.sales),worst_sale=min(r.pnl for r in b.sales),
            biggest_loss_exceeds_stop=any(r.pnl*100 < -15*r.spend for r in b.sales))
    return outcomes,pack('case,month,net,paid,sales,free,open,marked,all_paid,all_net',monthly),pack('case,name,net',attr)
