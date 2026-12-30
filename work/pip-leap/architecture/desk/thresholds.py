"""Illustration for the public desk. Integer units of 0.00001 micro-USDC, never used to vote."""
from pathlib import Path
from decimal import Decimal as D,localcontext,ROUND_FLOOR,ROUND_CEILING
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
HERE=Path(__file__).resolve().parent
PINS={
'ticket/Storage.json':'c7de0f3ee2e97a69b1a4d20539452a01940a988434f645894a21806748f4dab1',
'ticket/First/Size.json':'4d6489f4f9efc01347e8a682a8911502980ca824ae850e56042090a178f6a9a4',
'exit_lab/Frozen.json':'713be91c9e216e2ad301745edb15a076308fd8e2d84a89f91bb1989833717e82',
'exit_lab/exits-a.json':'a12265cd3c03e6edfa89184f1aca8d8daca6aa8ed00a48c444d16407df17fca2',
'../../pip-marks/live/book.py':'0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b',
'../../pip-marks/live/admission.py':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea'}
Q=100000
CAP=306450000
AMOUNTS=(420000,620000,723662)
STORAGE=(0,767350,1521825)
FEES=(50000,21000,5000)
FLAGS=(0,1)
def need(ok):
    if not ok:raise ValueError('invalid illustration')
def ceil(a,b):
    return (a+b-1)//b
def pct(level):
    return round(float(100*(level-1)),8)
def results(p,s,f,k):
    need(all(type(x)is int for x in (p,s,f,k))and p in AMOUNTS and s in STORAGE and f in FEES and k in FLAGS)
    fee=f*6129
    hold=s*6129
    principal=p*Q
    basis=principal+hold+fee
    need(420000*Q<=principal<basis<=820000*Q)
    # Sell x shares of the four synthetic shares, at a displayed price multiplier r.
    # Floor exactly once in the micro-unit, after the round-trip and stress factors.
    coef=Fraction(p*9680325452380952*(100-k),10**18)
    def trigger(n,d):
        return Fraction(basis*n,principal*d)
    def costed(mark,required,shares):
        return max(mark,Fraction(4*required,shares)/coef)
    tp1=trigger(6,5)
    tp2=trigger(7,5)
    move1=costed(tp1,ceil(basis*3+5*fee,5*Q),2)
    move2=costed(tp2,ceil(basis*7+20*fee,20*Q),1)
    cash=Fraction((basis+fee)//Q+1,1)/coef
    # This is the full-sale boundary used in the legacy research model, separate from live mark triggers.
    safe=Fraction((17*basis+20*fee)//(20*Q)+1,1)/coef
    def sale(r,units):
        return int(coef*r*units/4)*Q
    pivot=Fraction(1,10**16)
    for r,units,target in [(move1,2,6),(move2,1,7)]:
        good=lambda x:5*principal*x>=target*basis and 20*(sale(x,units)-fee)>=target*basis*units
        need(good(r)and not good(r-pivot))
    need(sale(cash,4)>basis+fee>=sale(cash-pivot,4))
    need(20*(sale(safe,4)-fee)>17*basis>=20*(sale(safe-pivot,4)-fee))
    proceeds=sale(Fraction(1),4)
    worst=min(97*principal//100,proceeds)-CAP
    gap=20*(proceeds-fee-CAP)>=19*principal
    stop=20*worst>17*basis
    return dict(amount=p,storage=s,fee=f,worse=k,basis=basis,deposit=hold,tx=fee,immediate=proceeds,
       markFirst=pct(tp1),markSecond=pct(tp2),first=pct(move1),second=pct(move2),positive=pct(cash),
       markStop=pct(trigger(17,20)),minSafe=pct(safe),gap=gap,stop=stop,
       change=proceeds-basis-fee,firstCash=sale(move1,2)-fee,secondCash=sale(move2,1)-fee)
def independently(r):
    p=r['amount'];fee=r['fee'];s=r['storage']
    with localcontext(prec=80):
        x=D(p)/10**6
        unit=D('0.00000006129')
        charge=unit*fee
        locked=s*unit
        held=x+locked+charge
        sale=x*D('0.9680325452380952')*(D('0.99')if r['worse']else 1)
        reserve=D('.0030645')
        q=D('.000001')
        floor=lambda d:d.quantize(q,rounding=ROUND_FLOOR)
        ceiling=lambda d:d.quantize(q,rounding=ROUND_CEILING)
        def check(key,v):
            actual=D(str(r[key]))
            need(abs(actual-100*(v-1))<D('0.000000006'))
        check('first',max(held*D('1.2')/x,2*ceiling(held*D('.60')+charge)/sale))
        check('second',max(held*D('1.4')/x,4*ceiling(held*D('.35')+charge)/sale))
        check('positive',(floor(held+charge)+q)/sale)
        check('minSafe',(floor(held*D('.85')+charge)+q)/sale)
        check('markStop',held*D('.85')/x)
        check('markFirst',held*D('1.2')/x)
        check('markSecond',held*D('1.4')/x)
        need(r['gap']==(floor(sale)-charge-reserve>=x*D('.95')))
        need(r['stop']==(min(x*D('.97'),floor(sale))-reserve>held*D('.85')))
        need(r['basis']==held*10**11 and r['change']==(floor(sale)-held-charge)*10**11)
def build():
    d=HERE.parent
    for fn,h in PINS.items():
        p=(d/fn).resolve()
        need(p.is_relative_to(d.parents[1])and sha256(p.read_bytes()).hexdigest()==h)
    inputs=json.loads((d/'ticket/First/Size.json').read_bytes())['profiles']
    need(inputs['rents']==[754475,767350]and inputs['source']==['ok','ok'])
    opts={x['principal']for x in inputs['grid']if x['token']==170 and x['mark']=='61.29'}
    need(opts==set(AMOUNTS))
    grid=[results(*v)for v in product(AMOUNTS,STORAGE,FEES,FLAGS)]
    for r in grid:independently(r)
    return dict(marks=grid,code=sha256(Path(__file__).read_bytes()).hexdigest(),hashes=list(PINS.values()))
if __name__=='__main__':
    a=build()
    print(len(a['marks']),'checked',a['code'])
    for r in a['marks']:
        if r['fee']==50000 and not r['worse']:
            print(*[r[k]for k in ['amount','storage','gap','stop','first','second','positive','minSafe']])
