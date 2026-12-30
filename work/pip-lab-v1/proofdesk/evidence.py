"""Explore a service using bounded invented cohorts. No client or merchant records."""
from decimal import Decimal as D,ROUND_CEILING
from functools import lru_cache
from math import fsum,exp,log,log1p,lgamma,isfinite
from pathlib import Path
from itertools import product
from hashlib import sha256
import sys,json,datetime
ROOT=Path(__file__).resolve().parent
def pin(p):return sha256(p.read_bytes()).hexdigest()
def pack(x):return (json.dumps(x,indent=1,sort_keys=True,ensure_ascii=True,allow_nan=False)+'\n').encode('ascii')
def save(p,b):
    if p.parent!=ROOT or p.resolve()!=p:raise ValueError('unexpected path')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    if p.read_bytes()!=b:raise ValueError('retain earlier artifact')
    return pin(p)
def inputs():return {p:pin(ROOT/p)for p in ['Plan.md','evidence.py','tests.py']}
def one_tail(n,x,p,upper):
    # Sum from the observed count outward on the smaller tail.
    term=exp(lgamma(n+1)-lgamma(x+1)-lgamma(n-x+1)+x*log(p)+(n-x)*log1p(-p))
    def terms():
        v=term
        yield v
        if upper:
            for j in range(x,n):
                v*=(n-j)/(j+1)*p/(1-p)
                if v<1e-23:break
                yield v
        else:
            for j in range(x,0,-1):
                v*=j/(n-j+1)*(1-p)/p
                if v<1e-23:break
                yield v
    return fsum(terms())
@lru_cache(maxsize=2048,typed=True)
def limit(n,x,lower):
    if not(type(n)is type(x)is int and type(lower)is bool and 1<=n<=20000 and 0<=x<=n):raise ValueError('group')
    if lower and not x:return 0.
    if not lower and x==n:return 1.
    lo,hi=(0.,x/n)if lower else(x/n,1.)
    for _ in range(60):
        mid=(lo+hi)/2
        if not lo<mid<hi:break
        z=one_tail(n,x,mid,lower)
        if (z<.025)==lower:lo=mid
        else:hi=mid
    u=(lo+hi)/2
    if not isfinite(u)or abs(one_tail(n,x,u,lower)-.025)>1e-9:raise ValueError('tail error')
    return u
MODE={'persistent':(6,6,'0.3'),'short':(3,3,'1'),'full':(6,6,'2'),'nonpayer':(6,5,'2')}
def money(x):return float(round(x,7))
def example(mode,n,rate):
    if type(rate)is not int or type(n)is not int or rate not in (8,10,11,12,13,15) or n not in (500,2000,5000,10000,20000) or mode not in MODE:raise ValueError('test grid')
    active,payers,s=MODE[mode]
    starts=D(s)
    hours=4+active*4+starts*12
    cost=hours*40
    need=(4000+cost)/D(payers)/D('.96')
    req=int(((need/D('.30')+100)/60).to_integral_value(rounding=ROUND_CEILING))
    c=n//10;t=n*rate//100
    raw=t-c
    floor=limit(n,t,True)-limit(n,c,False)
    def fee(x):
        incremental=x*60-100
        signed=max(D(0),incremental)*D('.30')
        after=signed*payers*D('.96')
        net=after-cost
        return dict(client_gain=money(incremental),one_fee=money(signed),received=money(after),net=money(net),margin=money(net-4000),at_goal=net>=4000 and hours<=80)
    low=fee(D(str(floor))*n);point=fee(D(raw))
    assert low['net']<=point['net'] and req>=1
    assert fee(D(req))['at_goal']and not fee(D(req-1))['at_goal']
    return dict(mode=mode,per_side=n,treatment_pct=rate,control=c,treated=t,active=active,paying=payers,starts=float(starts),
        trials_month=n*2*active,observed_extra=raw,lower_extra=money(n*floor),lower_pp=money(floor*100),change_pp=rate-10,
        hours=float(hours),labor=float(cost),need_fee=money(need),need_extra=req,need_lift_pp=money(D(req)*100/n),
        point=point,conservative=low)
def main():
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)and __debug__
    lock=ROOT/'Seal.json'
    if sys.argv[1:]==['freeze']:
        if lock.exists():raise ValueError('pinned')
        print(save(lock,pack(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),files=inputs()))))
        return
    if len(sys.argv)!=3 or sys.argv[1]!='compute' or sys.argv[2]!=pin(lock)or json.loads(lock.read_bytes())['files']!=inputs():raise ValueError('pinned computation')
    out=[example(*v)for v in product(MODE,(500,2000,5000,10000,20000),(8,10,11,12,13,15))]
    assert len(out)==120
    data=dict(scope='PIP-276 invented contrasts, no cash collected',frozen=pin(lock),grid=out)
    print(save(ROOT/'Cases.json',pack(data)))
    for r in out:
        if r['treatment_pct']==13 and(r['mode']=='full'or r['per_side']==2000):
            print(r['mode'],r['per_side'],r['point']['net'],r['conservative']['net'],r['lower_pp'],r['need_extra'])
if __name__=='__main__':main()
