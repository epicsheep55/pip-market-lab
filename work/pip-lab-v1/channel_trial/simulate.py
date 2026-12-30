"""One long at a time, strictly ordered, read-only archived price inputs."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from datetime import datetime,timezone
from itertools import product
from typing import NamedTuple
import re,json,sys

HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parent/'solana_history'/'three.csv'
INPUT='88e0ec45d043ba0509c482ba9c5d442343895a70c6f58e46807d2d557a78a563'
PLAN='86f06c49e2f61f8dbb19050d3bdfcbd97158298e25ddf53cac31d6723d0873eb'
NEXT='59dd546b00b1a242fa376770f21434a0c8826b7f56a248e8280f2b4dafb17c9a'
H=3600
P=620000
START=8000000
SYMBOLS=('JUPUSDT','PYTHUSDT','RAYUSDT')
def month(y,m):return int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())//H
FIRST,MID,END=month(2024,4),month(2025,8),month(2026,12)
PERIODS={'full':(FIRST,END),'early':(FIRST,MID),'late':(MID,END)}
def sha(b):return sha256(b).hexdigest()
def encoded(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')
def keep(f,value,new):
    b=encoded(value)
    if new and not f.exists():
        with f.open('xb')as dst:dst.write(b)
    assert not f.is_symlink() and f.read_bytes()==b
    return sha(b)

class Policy(NamedTuple):
    bps:int
    network:int
    deposit:int
    def sale(self,price,entry):
        assert price>0 and entry>0
        return P*(10000-self.bps)**2*price//(entry*100000000)-self.network
    def test(self,paid,cash):
        outlay=P+self.network+(0 if paid else self.deposit)
        if outlay>800000 or cash<10*outlay:
            return outlay,'cash'
        flat=self.sale(1,1)
        if 100*(flat-self.network)<95*P:
            return outlay,'immediate'
        if min(97*P-100*self.network,100*flat)<=85*outlay:
            return outlay,'stop'
        return outlay,None

POLICIES={'standard':Policy(50,1260,46041),'ceiling':Policy(50,3000,46041),
          'stress':Policy(150,3000,46041),'existing':Policy(50,1260,0),'free':Policy(0,0,0)}

class Bar(NamedTuple):
    open:int
    high:int
    low:int
    close:int

def price(s):
    assert re.fullmatch(r'[0-9]+(?:\.[0-9]{1,8})?',s)
    a,_,b=s.partition('.')
    x=int(a)*100000000+int(b.ljust(8,'0'))
    assert x>0
    return x

def parse(raw):
    lines=raw.decode('ascii').splitlines()
    assert lines and lines[0]=='symbol,utc,open,high,low,close'
    values={s:{}for s in SYMBOLS}
    last={}
    for row in lines[1:]:
        s,when,o,h,l,c=row.split(',')
        assert s in values and when.isdigit()
        seconds=int(when)
        assert seconds%H==0
        t=seconds//H
        assert month(2024,3)<=t<END and t>last.get(s,-1)
        bar=Bar(*map(price,(o,h,l,c)))
        assert bar.low<=min(bar.open,bar.close)<=max(bar.open,bar.close)<=bar.high
        values[s][t]=bar
        last[s]=t
    return values

def channel(s,d,n):
    # Signal bar ends at d. The six most recent hours are outside the channel.
    if not all(t in s for t in range(d-n-6,d)):return None
    return (s[d-1].close>max(s[t].high for t in range(d-126,d-6)) if n==120 else
            s[d-1].close<min(s[t].low for t in range(d-66,d-6)))

def signals(data,start,end):
    return {(k,d):(channel(s,d,120),channel(s,d,60))
            for k,s in data.items() for d in range(start,end,6)}

def passive(series,policy,start,end):
    outlay,reason=policy.test(False,START)
    if reason:return START
    if not all(t in series for t in range(start+1,end)):return None
    return START-outlay+policy.sale(series[end-1].open,series[start+1].open)

class Lot(NamedTuple):
    name:str
    decision:int
    entry:int
    price:int
    cost:int

def run(data,markers,rule,market,start,end,roster,benchmarks):
    assert start%6==0 and end%6==0 and start<end
    assert rule in ('hold','channel')
    roster=tuple(sorted(roster))
    held=None
    due=None
    waiting=None
    stats=Counter()
    ledger=[]
    cash=START
    named=set()
    locked=network=blocked=0
    unresolved=False
    # Diagnostic counts for all decisions even during a held lot.
    for d in range(start,end,6):
        stats['reviews']+=1
        for s in roster:
            v=markers[s,d][0]
            stats['signals']+=v is True
            stats['incomplete_signals']+=v is None
    for t in range(start,end):
        decision=t%6==0
        occupied=held is not None
        if waiting is not None:
            assert not occupied and due is None
            s,d,cost=waiting
            assert t==d+1 and not decision
            waiting=None
            bar=data[s].get(t)
            if bar is None:stats['cancelled']+=1
            else:
                held=Lot(s,d,t,bar.open,cost)
                network+=market.network
                locked+=cost-market.network-P
                named.add(s)
                cash-=cost
                stats['entries']+=1
                assert cash>=0
                due=(t+96,'hold',None) if rule=='hold' else (end-1,'end',None)
        if held is not None:
            lot=held
            row=data[lot.name].get(t)
            assert t<=due[0]
            if row is None:
                stats['missing_exit' if t==due[0] else 'missing_held']+=1
                unresolved=True
                break
            if t==due[0]:
                _,label,cap=due
                x=min(cap,row.open) if cap is not None else row.open
                net=market.sale(x,lot.price)
                network+=market.network
                cash+=net
                ledger.append([lot.name,lot.decision*H,lot.entry*H,t*H,label,lot.cost,net,net-lot.cost])
                held=due=None
                # A D open already used by an exit is never a new decision.
                assert occupied
                if decision:stats['busy']+=1
                continue
            if decision:
                stats['busy']+=1
                if rule=='channel':
                    cross=markers[lot.name,t][1]
                    if cross is None:
                        stats['missing_history']+=1
                        unresolved=True
                        break
                    if cross:due=t+1,'channel',None
            if 100*market.sale(row.low,lot.price)<=85*lot.cost:
                due=t+1,'stop',row.low
            continue
        if decision and not occupied:
            choice=next((s for s in roster if markers[s,t][0] is True),None)
            if choice is None:
                stats['quiet']+=1
            elif t+97>=end:
                stats['too_late']+=1
            else:
                stats['chosen']+=1
                cost,reason=market.test(choice in named,cash)
                if reason:
                    stats['blocked_'+reason]+=1
                    blocked+=1
                else:
                    waiting=(choice,t,cost)
    assert waiting is None and bool(held is not None)==unresolved
    assert network==market.network*(len(ledger)*2+int(unresolved))
    assert locked==market.deposit*len(named)
    assert cash==START+sum(z[7]for z in ledger)-(held.cost if unresolved else 0)
    assert stats['chosen']==stats['entries']+stats['cancelled']+blocked
    if not unresolved:
        assert sum(stats[k]for k in ['busy','quiet','too_late','chosen'])==stats['reviews']
    core=dict(cash=None if unresolved else cash,sales=len(ledger),positive=sum(r[-1]>0 for r in ledger),
              stops=sum(r[4]=='stop' for r in ledger),fees=network,locked=locked,blocked=blocked,
              unresolved=unresolved,best=max((r[7]for r in ledger),default=None),ledger=ledger,
              passive={s:benchmarks[s]for s in roster})
    diag=dict(counts=dict(stats),held_cost=held.cost if unresolved else 0,spendable=cash,
              without_best_fixed=None if unresolved or not ledger else cash-core['best'])
    return core,diag

def design():
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert sha((HERE/'Plan.md').read_bytes())==PLAN
    assert sha((HERE.parent/'channel_months'/'Plan.md').read_bytes())==NEXT
    assert sha(ARCHIVE.read_bytes())==INPUT
    return dict(study=PLAN,paired=NEXT,history=INPUT,version=1,methods={
        k:sha((HERE/k).read_bytes())for k in ('simulate.py','challenge.py')},
        paired_method=sha((HERE.parent/'channel_months'/'score.py').read_bytes()))

def score():
    raw=ARCHIVE.read_bytes()
    assert sha(raw)==INPUT
    data=parse(raw)
    assert all(len(d)==24120 for d in data.values())
    markers=signals(data,FIRST,END)
    results={}
    extra={}
    for (window,(start,end)),(cost,market) in product(PERIODS.items(),POLICIES.items()):
        bench={k:passive(s,market,start,end)for k,s in data.items()}
        for rule,omit in product(('hold','channel'),('none',*SYMBOLS)):
            key='|'.join((rule,window,cost,omit))
            symbols=[s for s in SYMBOLS if s!=omit]
            result,diag=run(data,markers,rule,market,start,end,symbols,bench)
            results[key]=result
            extra[key]=diag
    assert len(results)==len(extra)==120
    return results,extra

if __name__=='__main__':
    action,*rest=sys.argv[1:]
    assert action in ('seal','run','verify')
    pin=keep(HERE/'Design.json',design(),action=='seal')
    if action=='seal':
        assert not rest and not (HERE/'Paths.json').exists()
        print('sealed',pin)
    else:
        assert rest==[pin]
        cases,additional=score()
        h=keep(HERE/'Paths.json',cases,action=='run')
        a=keep(HERE/'Details.json',additional,action=='run')
        print(h,a,len(cases),sum(t['sales']for t in cases.values()),sum(t['unresolved']for t in cases.values()))
        for label in ('hold','channel'):
            key=label+'|full|standard|none'
            print(label,{k:v for k,v in cases[key].items() if k!='ledger'})
