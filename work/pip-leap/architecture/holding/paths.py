"""Exact arithmetic for the prespecified holding-time study. Inputs are released snapshots only."""
from fractions import Fraction
from collections import Counter
from statistics import mean
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'depth'))
import interior
from reconcile import referee,verify_frame

MICRO=100000
CENT=10000*MICRO
LAM=6129
PRINCIPAL=723662
CAP=820000
CURRENCY='USDC'
TERMS={'reuse':(50000,0),'low':(5000,0),'deposit':(50000,767350)}
COINS=('WSOL','JUP','RAY','PYTH')
LABELS=('same','short','next','full')
def check(ok,tag):
    if not ok:raise ValueError(tag)
def cost(fee,locked):
    check(type(fee) is int and 0<=fee<=50000 and type(locked)is int and 0<=locked<=10000000,'fee or deposit')
    entry=PRINCIPAL*MICRO+(fee+locked)*LAM
    cash=entry+fee*LAM
    return dict(fee=fee,locked=locked,entry=entry,within=entry<=CAP*MICRO,
                reserve=fee*LAM,cost=cash,flat=-(-cash//MICRO))
STRUCTURE={k:cost(*v) for k,v in TERMS.items()}
def proceeds(amount):
    check(type(amount)is int and 0<amount<2**64,'output')
    gross=(amount-PRINCIPAL)*MICRO
    net={k:amount*MICRO-v['cost']for k,v in STRUCTURE.items()}
    cap=(gross-1)//(2*LAM) if gross>0 else None
    return dict(sale=amount,gross=gross,net=net,fee_room=cap)
def price(info,asset,coin,amount):
    key=asset+'-'+CURRENCY
    p=info['pools'][key]
    out=asset if coin==CURRENCY else CURRENCY
    check(coin in (asset,CURRENCY),'wrong coin')
    check(type(amount)is int and 0<amount<2**64,'amount')
    try:
        their=referee.quote(key,p,coin,out,amount)
    except referee.Unpriced:
        their=None
    if not p['ok']:
        check(their is None,'unsupported')
        return dict(problem=p['why'])
    try:
        ours=interior.step(p,coin,amount)
    except interior.Refuse as e:
        check(their is None,'one-sided omission')
        return dict(problem=str(e))
    check(their is not None,'missing replica')
    for a,b in [('gross','gross'),('net','net'),('src','in'),('dst','out'),('received','output'),('sqrt_end','end')]:
        check(ours[a]==their[b],'arithmetic '+a)
    check(their['start']==p['sqrt']and their['in']==coin and their['out']==out,'pool or side')
    return dict(delivered=their['output'],debited=their['gross'],fee=their['gross']-their['net'])
def period(frames,timetable,buy,sell,asset,kind,purchase):
    left=frames[buy];right=frames[sell]
    planned=timetable[sell]-timetable[buy]
    timed=left['clock'] is not None and right['clock'] is not None
    elapsed=right['clock']-left['clock'] if timed else None
    row=dict(asset=asset,kind=kind,origin=buy,end=sell,planned=planned,elapsed=elapsed,
             entry=purchase.get('delivered'),buy_fee=purchase.get('fee'))
    if row['entry'] is None:return row|dict(why='Buy · '+purchase['problem'])
    if not timed:return row|dict(why='Missing end price')
    if kind=='same':check(buy==sell and elapsed==0,'same reading')
    elif right['bank']<=left['bank'] or abs(elapsed-planned)>120:
        return row|dict(why='Clock or slot')
    sale=price(right,asset,asset,row['entry'])
    if 'problem'in sale:return row|dict(why='Sell · '+sale['problem'])
    amount=sale['delivered']
    check(kind!='same' or amount<PRINCIPAL,'self gain')
    return row|dict(sell_fee=sale['fee'])|proceeds(amount)
def build(frames,timetable,n):
    check(type(n)is int and 2<=n<=9,'last pair')
    cohort=range(2,n+1)
    check(set(frames)=={str(j)+x for j in cohort for x in 'ab'},'frames')
    for tag,f in frames.items():
        check(f['slot']==tag,'label')
        verify_frame(f)
        check((f['bank']is None)==(f['clock']is None),'clock')
        if f['clock']is None:
            check(not any(p['ok']for p in f['pools'].values()),'absent bank')
        else:
            check(timetable[tag]-60<=f['clock']<timetable[tag]+92,'calendar')
    rows=[]
    for token in COINS:
        for j in cohort:
            k=str(j)+'a'
            purchase=price(frames[k],token,CURRENCY,PRINCIPAL)
            times=[('same',k),('short',str(j)+'b')]
            if j<n:times.append(('next',str(j+1)+'a'))
            if j==2 and n==9:times.append(('full','9b'))
            for label,tail in times:
                rows.append(period(frames,timetable,k,tail,token,label,purchase))
    return rows
def floorcheck(rows,proof):
    checked=Counter()
    for r in rows:
        if r['asset']=='WSOL' or r['kind']not in ('short','same'):continue
        examples=proof[int(r['origin'][0])]['readings']
        s,=[p for p in examples if p['asset']==r['asset']and p['style']=='direct']
        cut='immediate'if r['kind']=='same'else'delayed'
        check(s['buy'].get('atoms')==r['entry'],'quantity diverged')
        check(s[cut].get('atoms')==r.get('sale'),'exit diverged')
        checked['sales']+=1
        if 'sale' in r:
            check(Fraction(s[cut]['after_costs']['reuse'])*CENT==r['net']['reuse'],'cash diverged')
            checked['money']+=1
    return dict(checked)
def ratio(x):
    return None if not x else str(Fraction(sum(x),len(x)))
def stats(group):
    ok=[x for x in group if 'sale'in x]
    f=dict(planned=len(group),priced=len(ok),missing=dict(Counter(x['why']for x in group if 'why'in x)))
    for k in ['gross',*TERMS]:
        series=[x['gross']if k=='gross'else x['net'][k]for x in ok]
        f[k]=dict(avg=ratio(series),positive=sum(x>0 for x in series),tie=series.count(0))
    check(f['deposit']['positive']<=f['reuse']['positive']<=f['low']['positive']<=f['gross']['positive'],'fees')
    return f
def profile(rows,n):
    book={label:[x for x in rows if x['kind']==label]for label in LABELS}
    w=n-1
    check([len(v) for v in book.values()]==[w,w,w-1,int(w==8)],'denominator')
    detail={k:stats(v)for k,v in book.items()}
    early={x['origin']:x for x in book['short']}
    changes=[]
    for later in book['next']:
        short=early[later['origin']]
        check(short['entry']==later['entry'],'different entry')
        if 'sale' in later and 'sale' in short:
            changes.append(later['sale']-short['sale'])
    result=dict(detail=detail,matched=dict(planned=w-1,paired=len(changes),
         next_won=sum(x>0 for x in changes),ties=changes.count(0),short_won=sum(x<0 for x in changes),
         mean_micros=ratio(changes)),turnover=None)
    if detail['full']['priced']==1 and detail['short']['priced']==8:
        first=book['full'][0]
        gross=first['gross']-sum(x['gross']for x in book['short'])
        extra=7*2*50000*LAM
        many=sum(x['net']['reuse']for x in book['short'])
        difference=first['net']['reuse']-many
        check(difference==gross+extra and first['entry']==book['short'][0]['entry'],'breakdown')
        result['turnover']=dict(gross=gross,saved=extra,change=difference,once=first['net']['reuse'],shorts=many)
    return result
def review(rows,n):
    by={c:profile([r for r in rows if r['asset']==c],n) for c in COINS}
    check(sum(g['planned'] for x in by.values()for g in x['detail'].values())==len(rows),'counts')
    return by
