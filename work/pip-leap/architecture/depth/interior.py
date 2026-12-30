"""Integer one-band public price estimates on a fixed set of Solana pools.
No clients, credentials or user account inputs. A missing price stays absent.
"""
from fractions import Fraction as F
from functools import lru_cache
from decimal import Decimal,localcontext
from itertools import chain
from collections import Counter
Q=2**64
BOUND=443636
DEN=1000000
WATCH=('JUP','RAY','PYTH')
SPLD={'JUP':6,'PYTH':6,'RAY':6,'USDC':6,'WSOL':9}
# Q64 reciprocal square-root basis values in descending scale, transcribed as data.
# https://github.com/raydium-io/raydium-clmm/blob/master/programs/amm/src/libraries/tick_math.rs
BASIS=(
 18445821805675395072,
 18444899583751176192,
 18443055278223355904,
 18439367220385607680,
 18431993317065453568,
 18417254355718170624,
 18387811781193609216,
 18329067761203558400,
 18212142134806163456,
 17980523815641700352,
 17526086738831433728,
 16651378430235570176,
 15030750278694412288,
 12247334978884435968,
 8131365268886854656,
 3584323654725218816,
 696457651848324352,
 26294789957507116,
 37481735321082,
)
class Refuse(ValueError):pass
def demand(c,why):
    if not c:raise Refuse(why)
def integer(n,minimum=1,maximum=Q-1):
    demand(type(n)is int and minimum<=n<=maximum,'number out of bounds')
    return n
def ceildiv(x,y):
    return -(-x//y)
@lru_cache(maxsize=1024,typed=True)
def root(t):
    integer(t,-BOUND,BOUND)
    scaled=Q
    for j,m in enumerate(BASIS):
        if abs(t)&(1<<j):scaled=scaled*m//Q
    v=(Q*Q-1)//scaled if t>0 else scaled
    with localcontext()as ctx:
        ctx.prec=56
        spec=Decimal('1.0001')**(Decimal(t)/2)*Q
        demand(abs(v-spec)<spec/100_000_000,'tick boundary disagreement')
    return v
def band(t,step):
    integer(step,1,1000)
    integer(t,-BOUND,BOUND-1)
    low=t//step*step
    return root(low),root(low+step)
def interior(p,h):
    a,b=p['lower'],p['upper']
    return a+ceildiv(a,10**8)<h<b-ceildiv(b,10**8)

def shape(p):
    demand(p.get('ok')is True,'pool unavailable')
    for i in ('0','1'):
        mint=p.get('t'+i)
        demand(mint in SPLD and integer(p['d'+i],0,18)==SPLD[mint],'asset or units')
        integer(p['usable'+i])
    demand(p['t0']!=p['t1'],'self swap')
    tick,spacing=p['tick'],p['spacing']
    expected=band(tick,spacing)
    lo,hi=integer(p['lower'],1,Q*Q-1),integer(p['upper'],1,Q*Q-1)
    demand(expected==(lo,hi),'spacing mismatch')
    h=integer(p['sqrt'],1,Q*Q-1)
    demand(root(tick)<=h<root(tick+1),'tick mismatch')
    demand(interior(p,h),'start near boundary')
    integer(p['liquidity'],1,Q**2-1)
    integer(p['fee'],0,100000)
def step(p,coin,atoms):
    shape(p)
    integer(atoms)
    demand(coin in (p['t0'],p['t1']),'unknown input')
    h,L=p['sqrt'],p['liquidity']
    allowed=atoms*(DEN-p['fee'])//DEN
    demand(allowed>0,'fees consume input')
    if coin==p['t0']:
        nxt=ceildiv(L*Q*h,L*Q+allowed*h)
        a,b=L*(h-nxt),Q
        maxout=p['usable1']
        spot=F(h*h,Q*Q)
        dst=p['t1']
        cost=ceildiv(L*Q*(h-nxt),h*nxt)
    else:
        nxt=h+allowed*Q//L
        a,b=L*Q*(nxt-h),h*nxt
        maxout=p['usable0']
        spot=F(Q*Q,h*h)
        dst=p['t0']
        cost=ceildiv(L*(nxt-h),Q)
    demand(interior(p,nxt),'boundary or more ticks needed')
    demand(0<cost<=allowed,'indeterminate rounding')
    qty=a//b

    demand(0<qty<=maxout and qty<Q,'insufficient indicated inventory')
    demand(qty<allowed*spot,'outside curve')
    return dict(src=coin,dst=dst,gross=atoms,net=allowed,received=qty,
        curve_input=cost,unspent_or_fee=atoms-cost,sqrt_end=nxt,
        drag_bps=str((1-F(qty,1)/atoms/spot)*10000),
        net_drag_bps=str((1-F(qty,1)/allowed/spot)*10000),spot=str(spot))

PRINCIPAL=723662
def path(info,asset,style,reverse=False,amount=PRINCIPAL):
    demand(asset in WATCH and style in ('direct','bridge'),'unknown path')
    pools=info['pools']
    keys=[asset+'-USDC']if style=='direct'else['WSOL-USDC',asset+'-WSOL']
    coin=asset if reverse else 'USDC'
    start=amount
    if reverse:keys.reverse()
    log=[];spot=F(1)
    for k in keys:
        row=pools[k]
        try:
            if row.get('ok')is not True:raise Refuse(row.get('why','pool unavailable'))
            demand({row['t0'],row['t1']}==set(k.split('-')),'unexpected pool')
            entry=step(row,coin,amount)
        except Refuse as e:
            return dict(available=False,pool=k,reason=str(e),legs=log)
        amount=entry['received'];coin=entry['dst']
        spot*=F(entry['spot'])
        log.append(dict(pool=k,**entry))
    demand(coin==('USDC' if reverse else asset),'end mismatch')
    drag=(1-F(amount,start)/spot)*10000
    unit=F(10**(SPLD[asset]-6))
    ref=unit*spot if reverse else unit/spot
    return dict(available=True,legs=log,atoms=amount,drag_bps=str(drag),reference=str(ref))

def basis(locks):
    integer(locks,0,10_000_000)
    fee=F(6129,100000)*50000
    hold=F(6129,100000)*locks
    outlay=PRINCIPAL+hold+fee
    review=outlay+fee
    minoutput=ceildiv(review.numerator,review.denominator)
    return dict(deposits=locks,lock_micros=str(hold),fee_micros=str(fee),
                entry_micros=str(outlay),within=outlay<=820000,break_even=minoutput)
def compare_paths(first,last,rent):
    if rent is not None:integer(rent,1,5_000_000)
    b={'standard':basis(767350+754475),'reuse':basis(0)}
    if rent:b.update(one=basis(rent),two=basis(rent*2))
    elapsed=None
    if first['clock']is not None and last['clock']is not None:
        elapsed=last['clock']-first['clock']
    rows=[]
    for token in WATCH:
        for style in ('direct','bridge'):
            leg=path(first,token,style)
            data=dict(asset=token,style=style,buy=leg)
            for when,x in [('immediate',first),('delayed',last)]:
                if not leg['available']:
                    back=dict(available=False,reason='no initial quantity',legs=[])
                elif when=='delayed'and(elapsed is None or not 900<=elapsed<=1140 or last['bank']<=first['bank']):
                    back=dict(available=False,reason='unmatched time or slot',legs=[])
                else:back=path(x,token,style,True,leg['atoms'])
                if back['available']:
                    out=back['atoms']
                    demand(when!='immediate'or out<PRINCIPAL,'self crossing')
                    back['after_costs']={k:str((out-F(u['entry_micros'])-F(u['fee_micros']))/10000) for k,u in b.items()}

                    back['difference_bps']=str(F((out-PRINCIPAL)*10000,PRINCIPAL))
                    back['required_rise_pct']=str(100*(F(b['standard']['break_even'],out)-1))
                data[when]=back
            rows.append(data)
    return dict(elapsed=elapsed,terms=b,readings=rows)
