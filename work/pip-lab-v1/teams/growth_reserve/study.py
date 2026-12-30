"""PIP-251 lead ledger. Local adjusted units, delayed transfers, one balance."""
from __future__ import annotations
import sys, json
from datetime import date,timedelta
from dataclasses import dataclass,field
from decimal import Decimal as D, getcontext, ROUND_HALF_EVEN, ROUND_DOWN
from release import HERE, LAB, OLD, require

getcontext().prec=50
getcontext().rounding=ROUND_HALF_EVEN
ZERO=D(0)
ONE=D(1)
BASE=D(40000)
TARGET=D(4000)
CENTS=D('.01')
UNIT=D('.00000001')
HALF=D('.50')
DAY=timedelta(days=1)
POLICIES=('Keep','Protect','Split','SplitNoBTC','SplitNoETH','Pay','Hold')
COSTS=('Base','Stress')
TICKERS=('SPY','BTC','ETH','Core')
COINS=('BTC','ETH')
INVEST=('Split','SplitNoBTC','SplitNoETH')
W={'SPY':D('.8'),'BTC':D('.1'),'ETH':D('.1')}
EPS=D('1e-24')

def cents(x):
    require(x>=0,'negative budget')
    return x.quantize(CENTS,rounding=ROUND_DOWN)

def rates(cost,n):
    require(cost in COSTS and n in TICKERS,'invalid label')
    if n in COINS:
        return ZERO, D('.002') if cost=='Base' else D('.005')
    return ONE, D('.0005') if cost=='Base' else D('.002')

CHARGES={(c,n):rates(c,n) for c in COSTS for n in TICKERS}

def net(cost,n,gross):
    if not gross:
        return ZERO
    fix, rate=CHARGES[cost,n]
    return gross-fix-gross*rate

def preview(budget,price,cost,n,volume):
    budget=cents(budget)
    if budget<D(10):
        return ZERO,ZERO,ZERO,0
    require(price>0,'missing buy price')
    fix,rate=CHARGES[cost,n]
    units=((budget-fix)/(price*(ONE+rate))).quantize(UNIT,rounding=ROUND_DOWN)
    gross=units*price
    if n in COINS and (gross<5 or units>volume/100):
        return ZERO,ZERO,ZERO,1
    fee=fix+gross*rate
    require(units>0 and gross+fee<=budget,'invalid purchase')
    return units,gross+fee,fee,0

@dataclass
class DayMark:
    on:date
    px:dict
    coin_opens:dict
    volumes:dict
    prior_volumes:dict

@dataclass
class Month:
    label:str
    first:date
    fifth:date
    last:date
    end:date
    daily:list

def load():
    # Reuse only the prior independent-study source validators and calendar.
    sys.path.insert(0,str(OLD))
    import inputs
    sys.path.pop(0)
    source=json.loads((OLD/'Score.json').read_bytes())['source']
    stock=inputs.stock(inputs.read(LAB/'multi_asset'/'Adjusted.csv',source['stock']))
    coins={}
    for n in COINS:
        pair=[]
        for kind in ('prices','support'):
            name=kind+'/'+n+'.csv'
            pair.append(inputs.read(LAB/'three_places'/name,source['files'][name]))
        coins[n]=inputs.old_coin(*pair)
    require(len(stock)==2902 and all(len(x)==2587 for x in coins.values()),'coverage')
    blocks=inputs.blocks(stock,coins)
    answer=[]
    for b in blocks:
        d=date.fromisoformat(b.ym+'-01')
        prior=b.prev[0]
        daily=[]
        while d<=b.end.day:
            prior=stock.get(d,prior)
            prices={'SPY':prior,'Core':prior,**{n:coins[n][d][1] for n in COINS}}
            daily.append(DayMark(d,prices,{n:coins[n][d][0] for n in COINS},
                                {n:coins[n][d][2] for n in COINS},
                                {n:coins[n][d-DAY][2] for n in COINS}))
            d+=DAY
        require(b.buy.day+DAY<b.last_stock and b.last_stock<=b.end.day,'event order')
        answer.append(Month(b.ym,b.sale.day,b.buy.day,b.last_stock,b.end.day,daily))
    require(len(answer)==78 and sum(len(m.daily) for m in answer)==2373,'calendar')
    return answer

@dataclass
class Fall:
    peak:D
    peak_date:date
    dd:D=ZERO
    worst:D=ZERO
    from_day:date|None=None
    to_day:date|None=None
    from_value:D=ZERO
    to_value:D=ZERO
    def step(self,v,d):
        if v>self.peak:
            self.peak,self.peak_date=v,d
        drop=self.peak-v
        self.worst=max(self.worst,drop)
        if drop/self.peak>self.dd:
            self.dd=drop/self.peak
            self.from_day,self.to_day=self.peak_date,d
            self.from_value,self.to_value=self.peak,v

def amounts():
    return dict.fromkeys(TICKERS,ZERO)

@dataclass
class Ledger:
    policy:str
    cost:str
    cash:D=BASE
    due:D=ZERO
    locked:D=ZERO
    surplus:D=ZERO
    core_due:D=ZERO
    swept:D=ZERO
    h:D=D(44000)
    paid:D=ZERO
    fees:D=ZERO
    buys:int=0
    sales:int=0
    blocked:int=0
    qty:dict=field(default_factory=amounts)
    basis:dict=field(default_factory=amounts)
    pnl:dict=field(default_factory=amounts)
    first_lot:Fall|None=None
    first_lot_day:date|None=None
    first_qty:D=ZERO
    def settle(self):
        self.cash+=self.due
        self.surplus+=self.core_due
        self.due=self.core_due=ZERO
    @property
    def realized(self):
        return sum(self.pnl.values())
    def transfer(self):
        require(not self.due and not self.core_due and not any(self.qty[n] for n in W),
                'require full Growth settlement')
        q=self.cash+self.swept
        require(abs(q-BASE-self.realized)<EPS,'recovery counted twice')
        new=max(ZERO,q-self.h)
        t=ZERO if self.policy=='Keep' else cents(new*HALF)
        self.h=max(self.h,q)
        amount=t if self.policy=='Protect' else cents(t*HALF)
        self.locked+=amount
        self.surplus+=t-amount
        self.cash-=t
        self.swept+=t
        require(self.cash>=0 and self.swept<=(self.h-D(44000))*HALF and
                (not t or self.swept<=self.realized+EPS),'invalid transfer')
        return t
    def distribute(self,prev_liquid):
        if self.policy!='Pay':
            return ZERO
        p=cents(max(ZERO,min(TARGET,self.surplus,prev_liquid-BASE,self.realized-self.paid)))
        self.paid+=p
        self.surplus-=p
        require(not p or prev_liquid-p>=BASE,'principal used for distribution')
        return p
    def buy(self,n,price,budget,d,vol=None):
        qty,debit,fee,blocked=preview(budget,price,self.cost,n,vol)
        self.blocked+=blocked
        if not qty:
            return
        if n=='Core':
            require(self.policy in INVEST and debit<=self.surplus,'Core funding')
            self.surplus-=debit
            if not self.first_lot:
                self.first_lot=Fall(debit,d)
                self.first_lot_day=d
                self.first_qty=qty
        else:
            require(not self.qty[n] and not self.due and debit<=self.cash,'Growth funding')
            self.cash-=debit
        self.qty[n]+=qty
        self.basis[n]+=debit
        self.fees+=fee
        self.buys+=1
    def sell(self,n,price,vol=None):
        qty=self.qty[n]
        if not qty:
            return
        gross=price*qty
        credit=net(self.cost,n,gross)
        if n in COINS:
            require(gross>=5 and qty<=vol/100,'unpriced volume-constrained sale')
        require(credit>0,'unpriced sale')
        if n=='Core':
            self.core_due+=credit
        else:
            self.due+=credit
        self.pnl[n]+=credit-self.basis[n]
        self.fees+=gross-credit
        self.qty[n]=self.basis[n]=ZERO
        self.sales+=1
    def mark(self,prices):
        gross={n:q*prices[n] for n,q in self.qty.items()}
        exits={n:net(self.cost,n,x) for n,x in gross.items()}
        growth=self.cash+self.due+sum(exits[n] for n in W)
        invested=exits['Core']
        idle=self.surplus+self.core_due
        liquid=growth+self.locked+invested+idle
        basis=sum(self.basis.values())
        money=self.cash+self.due+self.locked+idle
        require(min(self.cash,self.due,self.locked,self.surplus,self.core_due)>=0,'overdraft')
        require(abs(money+self.paid+basis-BASE-self.realized)<EPS,'ledger mismatch')
        require(abs(idle+self.locked+self.paid+self.basis['Core']-self.pnl['Core']-self.swept)<EPS,
                'Core double use')
        coin_weight=(gross['BTC']+gross['ETH'])/(money+sum(gross.values()))
        return growth,invested,idle,liquid,coin_weight

def account(span,policy,cost,months):
    a=Ledger(policy,cost)
    key=dict(span=span,policy=policy,cost=cost)
    dd=Fall(BASE,months[0].daily[0].on)
    growth_dd=Fall(ONE,months[0].daily[0].on)
    month_dd=Fall(BASE,months[0].daily[0].on)
    low=lowest_liquid=last_economic=previous_l=previous_g=BASE
    gindex=ONE
    coin_peak=ZERO
    below=0
    monthly,resets=[],[]
    for i,m in enumerate(months):
        terminal=i+1==len(months)
        reset=i>0 and i%3==0 and policy!='Hold'
        entry=m.first if not i else m.fifth if reset else None
        closing=terminal or ((i+1)%3==0 and policy!='Hold')
        budgets={}
        for j,row in enumerate(m.daily):
            d=row.on
            t=ZERO
            if d==m.fifth:
                if reset:
                    require(a.due>0,'expected previous quarter sale')
                    a.settle()
                    old_h=a.h
                    q=a.cash+a.swept
                    t=a.transfer()
                    resets.append({**key,'day':d,'prior_high':old_h,'recovered':q,
                                   'sweep':t,'locked':a.locked,'budget':a.cash,
                                   'pre_buy_core':previous_l-a.cash,'growth_share':a.cash/previous_l})
                a.distribute(previous_l)
            if d==entry:
                budgets={n:cents(a.cash*w) for n,w in W.items()}
                a.buy('SPY',row.px['SPY'],budgets['SPY'],d)
                if policy in INVEST:
                    a.buy('Core',row.px['SPY'],a.surplus,d)
            if entry and d==entry+DAY:
                for n in COINS:
                    if policy!='SplitNo'+n:
                        # The prior UTC date before the US entry session can be in the last month.
                        vol=m.daily[j-1].prior_volumes[n]
                        a.buy(n,row.coin_opens[n],budgets[n],d,vol)
            if closing and d==m.last:
                a.sell('SPY',row.px['SPY'])
                if terminal:
                    a.sell('Core',row.px['Core'])
            if closing and d==m.end:
                for n in COINS:
                    a.sell(n,row.px[n],m.daily[j-1].volumes[n])
            growth,invested,idle,liquid,weight=a.mark(row.px)
            if a.first_lot:
                a.first_lot.step(net(cost,'Core',row.px['Core']*a.first_qty),d)
            economic=liquid+a.paid
            dd.step(economic,d)
            gindex*=(growth+t)/previous_g
            growth_dd.step(gindex,d)
            previous_g,previous_l=growth,liquid
            coin_peak=max(coin_peak,weight)
            below+=int(liquid<BASE)
            low=min(low,economic)
            lowest_liquid=min(lowest_liquid,liquid)
        month_dd.step(economic,d)
        monthly.append({**key,'month':m.label,'growth':growth,'locked':a.locked,'invested':invested,
                        'unlocked':idle,'liquid':liquid,'paid':a.paid,'economic':economic,
                        'change':economic-last_economic,'realized':a.realized,'fees':a.fees,
                        'swept':a.swept,'high':a.h,'buys':a.buys,'sales':a.sales,'blocked':a.blocked})
        last_economic=economic
    a.settle()
    require(not any(a.qty.values()) and abs(a.cash+a.surplus+a.locked-liquid)<EPS,'unpriced terminal')
    require(abs(economic-BASE-a.realized)<EPS and
            abs(sum(x['change'] for x in monthly)-a.realized)<EPS,'profit credited twice')
    require(dd.dd>=month_dd.dd,'month drawdown exceeds daily')
    result={**key,'months':len(months),'final':liquid,'paid':a.paid,'economic':economic,
            'net':economic-BASE,'locked':a.locked,'fees':a.fees,'buys':a.buys,'sales':a.sales,
            'blocked':a.blocked,'drawdown':dd.dd,'peak':dd.from_day,'trough':dd.to_day,
            'worst_dollars':dd.worst,'low':low,'growth_dd':growth_dd.dd,
            'first_lot_dd':a.first_lot.dd if a.first_lot else '',
            'peak_coins':coin_peak,'below_initial':below,'first_lot_date':a.first_lot_day or '',
            'monthly_dd':month_dd.dd,'low_ex_paid':lowest_liquid,
            'from_value':dd.from_value,'to_value':dd.to_value,
            **{n+'_profit':v for n,v in a.pnl.items()}}
    return monthly,result,resets

def replay():
    history=load()
    spans={'Long':history,'Early':history[:48],'Late':history[48:]}
    spans.update({history[i].label:history[i:i+12] for i in range(67)})
    all_months,results,all_resets=[],[],[]
    for span,months in spans.items():
        for cost in COSTS:
            for policy in POLICIES:
                rows,out,rr=account(span,policy,cost,months)
                results.append(out)
                all_months.extend(rows)
                all_resets.extend(rr)
    require(len(results)==980 and len(all_months)==13440,'scenario counts')
    return all_months,results,all_resets
