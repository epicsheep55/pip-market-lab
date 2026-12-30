"""Single-settlement, unleveraged growth comparison. Accepts local, validated blocks."""
from decimal import Decimal as D, getcontext, ROUND_HALF_EVEN, ROUND_FLOOR
from inputs import DAY,ASSETS,check
getcontext().prec=50
getcontext().rounding=ROUND_HALF_EVEN
Z=D(0)
ONE=D(1)
CAP=D(40000)
DUE=D(4000)
CORE=D('.80')
C10=D('.10')
CENT=D('.01')
STEP=D('.00000001')
MIN=D(10)
COIN_MIN=D(5)
COSTS={'Base':(D('.0005'),D('.002'),D('.002')),'Stress':(D('.002'),D('.005'),D('.005'))}
SPANS={'Long':(0,78),'Early':(0,48),'Late':(48,78),**{str(2020+i):(12*i,12*i+12) for i in range(6)}}
POLICY=('Gate','Mix','Index','Cash','GateBTC','GateETH','GateCore')
MODES=('Keep','Draw')
KEY='span policy cost mode'.split()
M_HEADER=KEY+'month gate prior_gross reserve cash open_cost realized fees gross liquid economic change due paid buys sales closures refused'.split()
O_HEADER=KEY+'month phase asset date units amount fee basis pnl'.split()

def floor(q,unit=CENT):
    return q.quantize(unit,rounding=ROUND_FLOOR)
def shares(policy,on):
    check(policy in POLICY,'no policy')
    if policy=='Index':return (ONE,Z,Z)
    if policy=='Cash':return (Z,Z,Z)
    if policy=='Mix':return (CORE,C10,C10)
    return (CORE,C10 if on and policy in ('Gate','GateBTC')else Z,C10 if on and policy in ('Gate','GateETH')else Z)
def targets(policy,gate,v,reserve,qty,mark):
    buys=[];sells=[]
    for w,n,p in zip(shares(policy,gate),qty,mark,strict=True):
        delta=(v-reserve)*w-p*n
        buys.append(delta if delta>=MIN else Z)
        sells.append(n if w==Z else floor(-delta/p,STEP) if delta<=-MIN else Z)
        check(Z<=sells[-1]<=n and not (buys[-1] and sells[-1]),'crossing')
    return buys,sells

class Purse:
    def __init__(self,span,policy,cost,mode):
        self.key=[span,policy,cost,mode]
        self.policy=policy
        self.rate=COSTS[cost]
        self.draw=mode=='Draw'
        self.cash=CAP;self.pending=Z
        self.qty=[Z,Z,Z]
        self.basis=[Z,Z,Z]
        self.real=self.fees=self.paid=Z
        self.positions=[];self.orders=[];self.months=[]
        self.prev=CAP
    def fee(self,j,gross):
        return gross*self.rate[j]+(ONE if j==0 and gross else Z)
    def mark(self,prices):
        amounts=[p*n for p,n in zip(prices,self.qty,strict=True)]
        raw=self.cash+self.pending+sum(amounts)
        return raw,raw-sum(self.fee(j,a)for j,a in enumerate(amounts))
    def checks(self):
        check(min(self.cash,self.pending,*self.qty,*self.basis)>=Z,'borrowing')
        check(all(bool(n)==bool(b) for n,b in zip(self.qty,self.basis)),'basis')
        check(abs(self.cash+self.pending+sum(self.basis)+self.paid-CAP-self.real)<D('1e-34'),'ledger identity')
    def trade(self,j,phase,amount,q):
        selling=(phase!='Buy')
        d=q.day+(DAY if j and phase!='End' else 0*DAY)
        if not j and phase=='End':d=self.block.last_stock
        if selling:n=amount
        else:
            budget=floor(amount)
            if budget<MIN:return
            n=floor((budget-(Z if j else ONE))/(q.px[j]*(ONE+self.rate[j])),STEP)
        if n==0:return
        check(n>0,'qty')
        gross=n*q.px[j]
        fees=self.fee(j,gross)
        if j and (n>q.volume[j-1]*CENT or gross<COIN_MIN):
            check(not selling,f'unpriced sale {self.key!s} {self.block.ym} {phase} {ASSETS[j]}')
            self.refused+=1
            return
        if selling:
            check(0<n<=self.qty[j] and gross>fees,'sale')
            used=self.basis[j] if n==self.qty[j]else self.basis[j]*n/self.qty[j]
            self.basis[j]-=used
            self.qty[j]-=n
            self.pending+=gross-fees
            pnl=gross-fees-used
            self.real+=pnl
            self.sales+=1
            self.closed+=int(self.qty[j]==0)
        else:
            used=gross+fees
            check(used<=budget<=self.cash and self.pending==0,'funding')
            self.qty[j]+=n
            self.basis[j]+=used
            self.cash-=used
            self.buys+=1;pnl=Z
        self.fees+=fees
        self.orders.append(self.key+[self.block.ym,phase,ASSETS[j],d.isoformat(),n,gross,fees,used,pnl])
        self.checks()
    def settle(self):
        self.cash+=self.pending
        self.pending=Z
    def distribute(self,r,liquid):
        if not self.draw:return Z
        p=floor(max(Z,min(r,self.cash,liquid-CAP,self.real-self.paid)))
        self.paid+=p
        self.cash-=p
        self.checks()
        return p
    def cycle(self,b,last=False):
        self.block=b
        self.sales=self.buys=self.closed=self.refused=0
        initial=not self.months
        v,l=self.mark(b.prev)
        r=floor(max(Z,min(DUE,l-CAP))) if self.draw and not initial else Z
        buy,sell=targets(self.policy,b.risk,v,r,self.qty,b.prev)
        for j,n in enumerate(sell):
            if n:self.trade(j,'Sell',n,b.sale)
        check(b.buy.day>b.sale.day+DAY,'sale before transfer')
        self.settle()
        if not initial:self.months[-1][M_HEADER.index('due')]=self.distribute(r,self.mark(b.pay_mark)[1])
        q=b.sale if initial else b.buy
        self.trade(0,'Buy',min(buy[0],self.cash),q)
        limit=C10*self.mark(q.px)[0]
        for j in (1,2):
            before=len(self.orders)
            room=max(Z,limit-self.qty[j]*q.px[j])
            self.trade(j,'Buy',min(buy[j],self.cash,room),q)
            if len(self.orders)>before:
                check(self.qty[j]*q.px[j]+self.orders[-1][O_HEADER.index('fee')]<=limit,'growth cap')
        due=Z
        start_liquid=self.mark(b.end.px)[1]
        if last:
            for j in range(3):
                if self.qty[j]:self.trade(j,'End',self.qty[j],b.end)
            self.settle()
            check(abs(self.cash-start_liquid)<D('1e-36'),'terminal')
            due=self.distribute(DUE,self.cash)
        gross,liquid=self.mark(b.end.px)
        total=liquid+self.paid
        change=total-self.prev
        self.months.append(self.key+[b.ym,int(b.risk),v,r,self.cash,sum(self.basis),self.real,self.fees,
                                      gross,liquid,total,change,due,self.paid,self.buys,self.sales,self.closed,self.refused])
        self.positions.append(self.key+[b.ym,*(a*n for a,n in zip(b.end.px,self.qty)),*self.qty,*self.basis])
        self.prev=total
        self.checks()
    def run(self,blocks):
        for i,b in enumerate(blocks):
            self.cycle(b,last=i==len(blocks)-1)
        check(self.paid==sum(r[M_HEADER.index('due')]for r in self.months),'draw mismatch')
        check(self.cash+self.paid==self.prev and not any(self.qty) and not self.pending,'settlement')
        return self
P_HEADER=KEY+'month spy btc eth spy_units btc_units eth_units spy_basis btc_basis eth_basis'.split()
def all_cases(blocks):
    for span,(lo,hi) in SPANS.items():
        for policy in POLICY:
            for cost in COSTS:
                for mode in MODES:
                    yield Purse(span,policy,cost,mode).run(blocks[lo:hi])
