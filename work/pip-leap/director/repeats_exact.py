"""Independent exact reference for the fixed cooldown experiment. Synthetic inputs only."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations
from math import comb,prod
from pathlib import Path
import json,random,sys
HOME=Path(__file__).resolve().parent
PROTOCOL='8f90a1e70fda5fbfffa0de7a9123f3e62ea40ea1a08fd6bc30774c209f88b185'
ZERO=Q(0)
def verify_protocol():
    path=HOME.parent/'architecture'/'repeats'/'Repeats.md'
    assert sha256(path.read_bytes()).hexdigest()==PROTOCOL
def avg(series):
    s=list(series)
    return sum(s,ZERO)/len(s) if s else None
def var(series):
    s=list(series)
    a=avg(s)
    return avg((x-a)**2 for x in s)
@dataclass(frozen=True)
class Pick:
    base:str
    quote:str
    gross:Q|None
    def net(self):
        assert self.gross is not None
        return self.gross*Q(998,1000)-Q(1,5)
@dataclass(frozen=True)
class Resolved:
    start:int
    rows:tuple
    repeated:tuple
    def metrics(self):
        r=tuple(x.net() for x in self.rows)
        k,m=len(r),sum(self.repeated)
        assert 1<=k<=9 and k==len(self.repeated)
        skipped=[x for x,b in zip(r,self.repeated) if b]
        kept=[x for x,b in zip(r,self.repeated) if not b]
        original=avg(r)
        policy=sum(kept,ZERO)/k
        lift=policy-original
        baseline=-original*m/k
        mix=avg(kept)-avg(skipped) if skipped and kept else None
        weight=Q(m*(k-m),k*k)
        skip_cost=Q(m,5*k)
        price=-sum((x.gross for x,b in zip(self.rows,self.repeated) if b),ZERO)*Q(998,1000)/k
        assert lift==skip_cost+price
        assert lift-baseline==weight*(mix or ZERO)
        control_var=weight*var(r)/(k-1) if k>1 else ZERO
        return dict(start=self.start,k=k,m=m,original=original,skip=policy,effect=lift,baseline=baseline,
                    relative=lift-baseline,mix=mix,mix_weight=weight,variance=control_var,
                    expense=skip_cost,price=price)
    def control(self):
        r=[x.net() for x in self.rows]
        h=self.metrics()
        K,k=h['k'],h['m']
        costs={s:-sum((r[i]for i in s),ZERO)/K for s in combinations(range(K),k)}
        assert len(costs)==comb(K,k)
        assert avg(costs.values())==h['baseline'] and var(costs.values())==h['variance']
        return costs

ORDER='majors networks scaling defi ai infrastructure gaming payments memes'.split()
def valid(packet):
    if not isinstance(packet,tuple) or len(packet)!=9:return False
    picks=[x for x in packet if x is not None]
    return all(isinstance(x,Pick) and x.base and x.quote in ('USDT','USDC')
               and (x.gross is None or isinstance(x.gross,Q) and x.gross>=-100) for x in picks) and len({x.base for x in picks})==len(picks)

def resolve(records,last):
    # One-based scheduled starts, including warmup 7 and 8. Invalid packet = False.
    assert 8<=last<=60
    results=[]
    reasons={}
    switch=[]
    for start in range(9,last+1):
        packets=[records.get(start-j) for j in range(3)]
        if not all(valid(v) for v in packets):
            reasons[start]='invalid_history'
            continue
        now,a,b=packets
        if not any(now):
            reasons[start]='empty'
            continue
        picks=[]
        repeats=[]
        for i,x in enumerate(now):
            if x is None:continue
            matches=[y for y in (a[i],b[i])if y is not None and y.base==x.base]
            if any(x.quote!=y.quote for y in matches):switch.append((start,ORDER[i],x.base))
            picks.append(x)
            repeats.append(bool(matches))
        if any(x.gross is None for x in picks):
            reasons[start]='unpriced'
            continue
        reasons[start]='priced'
        results.append(Resolved(start,tuple(picks),tuple(repeats)))
    return results,reasons,switch

def controls(events,*,limit=50000):
    if not events:return None
    from math import lcm
    assert sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12)
    assert [e.start for e in events]==sorted(set(e.start for e in events))
    target=sum(e.metrics()['effect'] for e in events)
    raw=[(e.metrics(),e.control()) for e in events]
    scale=lcm(*(v.denominator for _,out in raw for v in out.values()))
    cut=int(target*scale)
    assert cut==target*scale
    pool=[(s['k'],s['m'],{p:int(v*scale)for p,v in d.items()}) for s,d in raw]
    def greater(x):return (x-cut)*10**12>=-scale*len(events)
    rng=random.Random(17281)
    count=0
    for _ in range(10000):
        value=sum(d[tuple(sorted(rng.sample(range(k),m)))] for k,m,d in pool)
        count+=greater(value)
    ways=prod(len(d) for _,_,d in pool)
    variance=sum(s['variance']for s,_ in raw)/len(events)**2
    expectation=avg(s['baseline']for s,_ in raw)
    response=dict(expected=expectation,variance=variance,draws=10000,at_least=count,ways=ways,exact_at_least=None)
    # Convolve small synthetic distributions as a separate check on estimation error.
    if ways<=limit:
        counts=Counter({0:1})
        for k,m,d in pool:
            enlarged=Counter()
            for a,n in counts.items():
                for x in d.values():enlarged[a+x]+=n
            counts=enlarged
        assert sum(counts.values())==ways
        assert Q(sum(x*n for x,n in counts.items()),ways*scale*len(events))==expectation
        response['exact_at_least']=sum(n for x,n in counts.items() if greater(x))
    return response

def summarize(events):
    report=[e.metrics() for e in events]
    use=[e for e in events if any(e.repeated)]
    impacts=defaultdict(Q)
    direction=Counter()
    for e in use:
        for x,b in zip(e.rows,e.repeated):
            if not b:continue
            net=x.net()
            impacts[x.base]-=net/len(e.rows)
            direction['missed' if net>0 else 'avoided' if net<0 else 'ties']+=1
    sums=sum((s['effect'] for s in report),ZERO)
    assert sum(impacts.values(),ZERO)==sums
    measures=('original','skip','effect','baseline','relative','expense','price')
    result={k:avg(s[k] for s in report) for k in measures}
    result.update(populated=len(events),fresh_minus_repeat=avg(s['mix'] for s in report if s['mix'] is not None),
                  half1=avg(s['effect']for s in report if s['start']<=34),
                  half2=avg(s['effect']for s in report if s['start']>=35),
                  base_muted={a:(sums-v)/len(report) for a,v in impacts.items()},
                  best_dropped=(sums-max(s['effect']for s in report))/(len(report)-1) if len(report)>1 else None,
                  positive=sum(s['effect']>0 for s in report),ties=sum(s['effect']==0 for s in report),
                  repeated=direction,control=controls(events))
    return result

def fixtures():
    def p(base,g=0,q='USDT'):
        return Pick(base,q,Q(g) if g is not None else None)
    def event(*picks):
        return picks+(None,)*(9-len(picks))
    A,B,C=p('A'),p('B'),p('C')
    books={7:event(p('A',0,'USDC')),8:event(A,B),9:event(p('A',-1),B,p('C',1)),
           10:event(p('A',None),B),11:event(A),12:event(),13:event(B,C),14:event(C,B)}
    e,r,s=resolve(books,14)
    assert r=={9:'priced',10:'unpriced',11:'priced',12:'empty',13:'priced',14:'priced'}
    assert s==[(9,'majors','A')]
    assert [v.repeated for v in e]==[(True,True,False),(True,),(False,False),(False,False)]
    assert e[1].metrics()['effect']==Q(1,5) and e[1].metrics()['relative']==0
    assert e[0].metrics()['mix_weight']==Q(2,9)
    # Invalid packet masks three decisions inclusive, an absent bid masks only one.
    for bad in (event(A,A),False,(),event(p('',0)),event(p('Y',0,'EUR'))):
        now=dict(books)
        now[10]=bad
        _,rs,_=resolve(now,14)
        assert [k for k,v in rs.items() if v=='invalid_history']==[10,11,12]
        assert rs[13]=='priced'
    assert summarize([])['effect'] is None and summarize([])['control'] is None
    assert summarize(e[:1])['best_dropped'] is None
    enumerated=0
    for k in range(1,10):
        for m in range(k+1):
            seq=Resolved(9,tuple(p(str(i),i-1) for i in range(k)),tuple(i<m for i in range(k)))
            seq.control()
            enumerated+=1
    assert enumerated==54
    mix=[Resolved(9,(p('A',-1),p('B',0)),(True,False)),
         Resolved(11,(A,),(True,)),
         Resolved(34,(p('A',2),p('C',1),p('D',-1)),(True,False,True)),
         Resolved(35,(p('C',1),p('A',1)),(False,False))]
    small=summarize(mix)
    assert small['control']['ways']==6
    return dict(synthetic=True,protocol=PROTOCOL,enumerated_k_m=enumerated,status=r,switch=s,
                scheduled=summarize(e),exact_case=small)

if __name__=='__main__':
    verify_protocol()
    result=fixtures()
    buf=(json.dumps(result,indent=2,default=lambda x:str(x))+'\n').encode()
    path=HOME/'repeats-synthetic.json'
    if path.exists():assert buf==path.read_bytes()
    else:
        with path.open('xb') as f:f.write(buf)
    print(sha256(buf).hexdigest())
    print(result['scheduled']['control'],result['exact_case']['control'])
