"""Read-only price arithmetic for a verified, finite interval of fixed-fee CLMM ticks."""
from fractions import Fraction as F
import interior as one
Q=one.Q
MAX=Q**2-1
RATE=10**6
LIMIT=8
class NoPrice(ValueError):pass
def require(test,msg):
    if not test:raise NoPrice(msg)
def integer(n,lo=1,hi=Q-1):
    require(type(n)is int and lo<=n<=hi,'quantity or tick out of range')
    return n
def up(n,d):
    require(n>=0 and d>0,'invalid ratio')
    return (n+d-1)//d

def bracket(h,s):
    """Find a terminal spacing interval, refusing endpoints with too little separation."""
    integer(h,1,MAX)
    integer(s,1,1000)
    lo,hi=-one.BOUND,one.BOUND
    require(one.root(lo)<h<one.root(hi),'price outside limits')
    while hi-lo>1:
        t=(lo+hi)//2
        if one.root(t)<=h:lo=t
        else:hi=t
    left,right=one.band(lo,s)
    require(left+up(left,10**8)<h<right-up(right,10**8),'end near boundary')
    return lo

def delta(h,t,L,down):
    """Input rounds up, output down. A is token 0 and B token 1."""
    require(h>t if down else t>h,'direction')
    span=L*abs(t-h)
    a,b=span*Q,h*t
    need,out=(up(a,b),span//Q)if down else (up(span,Q),a//b)
    return integer(need),integer(out,0)

def distance(p,down,book):
    s=p['spacing']
    require(book and book.get('label')=='checked','no verified tick interval')
    width=60*s
    start,end=integer(book['low'],-one.BOUND-width,one.BOUND),integer(book['high'],-one.BOUND,one.BOUND+width)
    require(start%width==0 and end%width==0 and 1<=(end-start)//width<=3 and start<=p['tick']<end,
        'starting array outside coverage')
    prev=start-1
    targets=[]
    for item in book['levels']:
        i=integer(item['tick'],-one.BOUND,one.BOUND)
        require(prev<i<end and i%s==0,'unordered ticks')
        prev=i
        amount=integer(item['gross'],0,MAX)
        integer(item['net'],1-2**127,2**127-1)
        require(type(item['orders'])is bool and (amount>0 or item['orders'])and
                abs(item['net'])<=amount and (item['net']+amount)%2==0,'ambiguous liquidity')
        if (i<=p['tick'])==down:targets.append(item)
    return list(reversed(targets))if down else targets

def expanded(pool,token,qty,book):
    one.shape(pool)
    integer(qty)
    require(token in (pool['t0'],pool['t1']),'source')
    down=token==pool['t0']
    h,capital,fee=pool['sqrt'],pool['liquidity'],pool['fee']
    start=h
    left,output=qty,0
    paid=charges=0
    crossed=0
    steps=[]
    for level in distance(pool,down,book):
        require(not level['orders'],'limit order on path')
        target=one.root(level['tick'])
        cap,ret=delta(h,target,capital,down)
        net=left*(RATE-fee)//RATE
        require(net>0,'insufficient after fee')
        before=left
        # Every level selected as an endpoint must be possible from this interval.
        next_depth=integer(capital+(-level['net'] if down else level['net']),0,MAX)
        require(level['gross']<=capital+next_depth,'departures exceed active liquidity')
        if net>=cap:
            cost=cap
            out=ret
            price=target
            charge=up(cost*fee,RATE-fee)
            left-=cost+charge
            require(0<left<before,'ends on initialized tick')
            require(crossed<LIMIT,'crossing limit')
            new=integer(next_depth,1,MAX)
            crossed+=1
        else:
            price=up(capital*Q*h,capital*Q+net*h) if down else h+net*Q//capital
            require((target<price<h) if down else (h<price<target),'insufficient price movement')
            cost,out=delta(h,price,capital,down)
            require(0<cost<=net and out<=ret,'inconsistent fraction')
            charge=left-cost
            left=0
            new=capital
        require(charge>=up(cost*fee,RATE-fee)and cost+charge+left==before,'fee mismatch')
        require(out>0,'dust step')
        output=integer(output+out)
        charges+=charge;paid+=cost
        steps.append(dict(target=level['tick'],price0=h,price1=price,before=capital,after=new,
                      reached=price==target,amount=cost,fee=charge,out=out,left=left))
        h,capital=price,new
        if left==0:break
    require(left==0,'no verified next target')
    require(output<=pool['usable1'if down else 'usable0'],'inventory below output')
    require(qty==paid+charges,'unreconciled debit')
    spot=F(start*start,Q*Q)if down else F(Q*Q,start*start)
    require(F(output)<paid*spot,'outside curve')
    tick=bracket(h,pool['spacing'])
    require(tick//pool['spacing']!=pool['tick']//pool['spacing'],'no verified interval change')
    return dict(src=token,dst=pool['t1'if down else 't0'],gross=qty,net=paid,received=output,
        curve_input=paid,unspent_or_fee=charges,sqrt_end=h,spot=str(spot),
        detail=steps,crossed=crossed,new_tick=tick)

def leg(pool,coin,atoms,book=None):
    try:
        r=one.step(pool,coin,atoms)
        return r|dict(crossed=0,method='baseline')
    except one.Refuse as e:
        if str(e)!='boundary or more ticks needed':raise NoPrice(str(e))from None
    try:
        return expanded(pool,coin,atoms,book)|dict(method='extended')
    except one.Refuse as e:raise NoPrice(str(e))from None

def path(snapshot,books,asset,style,amount,back=False):
    require(asset in one.WATCH and style in ('direct','bridge') and type(back)is bool,'path')
    token=asset if back else 'USDC'
    keys=[asset+'-USDC'] if style=='direct' else ['WSOL-USDC',asset+'-WSOL']
    if back:keys.reverse()
    ordered=[]
    for k in keys:
        try:
            state=snapshot['pools'][k]
            require(state.get('ok')is True,state.get('why','pool unavailable'))
            require(set(k.split('-'))=={state['t0'],state['t1']},'unexpected pool')
            r=leg(state,token,amount,books.get(k))
        except NoPrice as e:
            return dict(available=False,pool=k,reason=str(e),legs=ordered)
        token,amount=r['dst'],r['received']
        ordered.append(r|dict(pool=k))
    require(token==('USDC'if back else asset),'destination')
    return dict(available=True,legs=ordered,atoms=amount)
