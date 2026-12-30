"""Pure integer economics. There is no wallet or trading client in this module."""
from dataclasses import dataclass
from collections import Counter
UNIT=1_000_000
LAMPORTS=1_000_000_000
BPS=10_000
CASH=8*UNIT
CAP=800_000
GAS={'reference':(0,50000),'standard':(75,50000),'stress':(150,100000)}
PRINCIPAL=(620000,420000)
ACC=('reuse','target','target_bridge')
ENT=1792106405
OUT=1792107305
def check(cond,why='arithmetic'):
    if not cond:raise ValueError(why)
def ceil(n,d):return -(-n//d)
def fraction(n,b):return tuple(ceil(x*n,BPS)for x in b)
def pay(spend,rates):
    check(type(spend)is int and spend>0 and len(rates)==4 and all(type(i)is int and 0<=i<=BPS for i in rates))
    q=spend*BPS//(BPS+sum(rates))
    fees=fraction(q,rates)
    return min(q,spend-sum(fees)),fees
@dataclass(frozen=True)
class Snapshot:
    x:int
    y:int
    physical:int
    rates:tuple
    def __post_init__(self):
        check(all(type(n)is int and n>0 for n in (self.x,self.y,self.physical)))
        check(len(self.rates)==4 and all(type(v)is int and 0<=v<=BPS for v in self.rates))

def entry(p,usd,mark,cut):
    check(0<=cut<BPS and usd in PRINCIPAL and mark>0)
    lamports=usd*LAMPORTS*(BPS-cut)//(mark*BPS)
    if not lamports:return 'no_lamports',0
    g,charges=pay(lamports,p.rates)
    if g<=1:return 'net_zero',0
    check(g+sum(charges)<=lamports)
    effective=g-1
    lot=p.x*effective//(p.y+effective)
    if lot==0:return 'lot_zero',0
    if 100*lot*p.y < 99*effective*p.x:return 'impact',0
    return 'priced',lot

def liquidation(p,lot,mark,cut):
    check(0<=cut<BPS and lot>0 and mark>0)
    gross=p.y*lot//(p.x+lot)
    if gross<=0:return 'gross_zero',0
    charges=fraction(gross,p.rates)
    if gross-charges[0]>p.physical:return 'reserve',0
    net=gross-sum(charges)
    if net<=0:return 'cost',0
    if 100*gross*p.x<99*lot*p.y:return 'impact',0
    result=net*mark*(BPS-cut)//(LAMPORTS*BPS)
    if result<=0:return 'rounded_zero',0
    return 'priced',result

def charge(mark,units):
    return ceil(mark*units,LAMPORTS)
def locked(profile,modern,price):
    check(profile in ACC and type(modern)is bool)
    if profile=='reuse':return 0
    return charge(price,767350 if modern else 754475)+(charge(price,754475)if profile=='target_bridge'else 0)
def passive(usd,p,q):
    return (usd*LAMPORTS//p)*q//LAMPORTS-usd

def session(market,unit,case,accounts,buyref,sellref):
    a=market['buy']
    b=market['sell']
    cut,lamports=GAS[case]
    fee=charge(buyref,lamports)
    cost=fee+charge(sellref,lamports)
    deposit=locked(accounts,market['modern'],buyref)
    reserved=unit+fee*2+deposit
    o=dict(budget=reserved<=CAP,reserve=reserved,locked=deposit,fees=cost,passive=passive(unit,buyref,sellref))
    tag,lot=(entry(a,unit,buyref,cut)if isinstance(a,Snapshot)else (a,0))
    o['opening']=tag
    if tag!='priced':return dict(o,result='unavailable')
    o['quantity']=lot
    if not o['budget']:return dict(o,result='capacity')
    tag,back=(liquidation(b,lot,sellref,cut)if isinstance(b,Snapshot)else (b,0))
    o['closing']=tag
    basis=unit+cost
    if tag!='priced':
        return dict(o,result='unpriced',zero_spendable=-basis-deposit,zero_economic=-basis)
    return dict(o,result='priced',returned=back,economic=back-basis,spendable=back-basis-deposit,
                  zero_spendable=back-basis-deposit,zero_economic=back-basis)
def combine(values):
    counts=Counter(v['result']for v in values)
    buy=Counter(v['opening']for v in values)
    sell=Counter(v['closing']for v in values if 'closing'in v)
    settled=[v for v in values if v['result']=='priced']
    def add(label,rows):
        return sum(v[label]for v in rows)if rows else None
    def data(field):
        amounts=[v[field]for v in settled]
        return dict(total=add(field,settled),gains=sum(n>0 for n in amounts),flat=sum(n==0 for n in amounts),
                    losses=sum(n<0 for n in amounts),best=max(amounts,default=None),worst=min(amounts,default=None),
                    above_passive=sum(v[field]>v['passive']for v in settled))
    exposed=[v for v in values if v['result']in ('unpriced','priced')]
    check(counts['priced']+counts['unpriced']==sum(sell.values()))
    check(buy['priced']==len(exposed)+counts['capacity'])
    return dict(opportunities=len(values),outcomes={k:counts[k]for k in ('unavailable','capacity','priced','unpriced')},
                budget_fits=sum(v['budget']for v in values),purchases=dict(buy),sales=dict(sell),
                spendable=data('spendable'),economic=data('economic'),zero_spendable=add('zero_spendable',exposed),
                zero_economic=add('zero_economic',exposed),network=add('fees',settled),held=add('locked',settled),
                passive=add('passive',settled))
