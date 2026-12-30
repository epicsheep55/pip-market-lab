"""Scope of reported zero-fee events in one closed historical archive fragment."""
from collections import Counter,defaultdict
from pathlib import Path
from hashlib import sha256
from dataclasses import dataclass
import json
import sys

HERE=Path(__file__).resolve().parent
PRIOR=HERE.parent/'pool_charges'
PLAN='98af442ab45a4c6128e23fada1db4e201b03df1455b00ae321f31fbd156918ff'
METRICS='76cb01878ce53e8d6ea08ebf2bcd53e13177ddda12540289c9f08d421547b213'
CODE='216c1e1a82d984bcf7167914f61922c3c6976fb5b225affdd5403e437fe76632'
STOP=1792108800

def digest(f):
    return sha256(f.read_bytes()).hexdigest()

@dataclass(frozen=True,slots=True)
class Seen:
    tx:tuple
    ts:int
    tag:str
    before:tuple
    after:tuple
    rates:tuple
    side:str

def compare(last,now):
    if last is None:return 'no_predecessor'
    if last.tx==now.tx:return 'same_transaction'
    if last.tag!='none'or now.tag!='none':return 'event_exception'
    if last.after!=now.before:return 'reserve_change'
    if last.rates!=now.rates:return 'rate_change'
    return 'usable'

def amount(n):
    return 0 if n<1000 else 1 if n<100000 else 2 if n<4000000 else 3

def stats(values):
    data=sorted(values)
    bins=Counter(map(amount,data))
    return dict(n=len(data),minimum=min(data,default=None),maximum=max(data,default=None),
        median=data[(len(data)-1)//2]if data else None,bands=[bins[i]for i in range(4)])

class Observe:
    def __init__(self):
        self.last={}
        self.first={}
        self.points={}
        self.ordered=set()
        self.positive=set()
        self.buy=set()
        self.sell=set()
        self.tx=set()
        self.first_period={}
        self.sizes=defaultdict(list)
        self.direction=Counter()
        self.fees=Counter()
        self.methods=Counter()
        self.flags=Counter()
        self.prior=Counter()
        self.times=Counter()
        self.earliest=defaultdict(dict)

    def add(self,k,now,gross,fee,method,modern,special):
        prev=self.last.get(k)
        label=compare(prev,now)
        self.last[k]=now
        valid=now.tag=='none'
        zero=not any(now.rates)
        if k in self.first and k not in self.points:
            start,_=self.first[k]
            if start.ts+960<=STOP and 900<=now.ts-start.ts<960:
                self.points[k]=(label,valid,zero,now.side)
        if valid and not zero:
            self.positive.add(k)
        if valid and zero:
            assert gross>0 and now.side in ('buy','sell')
            if now.side=='buy':
                self.buy.add(k)
                self.first.setdefault(k,(now,label))
                if now.tx not in self.earliest[k]:
                    self.earliest[k][now.tx]=now.ts
                else:
                    assert self.earliest[k][now.tx]==now.ts
            else:
                self.sell.add(k)
                if k not in self.ordered and any(tx<now.tx and t<now.ts for tx,t in self.earliest[k].items()):
                    self.ordered.add(k)
            self.tx.add(now.tx)
            self.sizes[now.side].append(gross)
            self.sizes['total'].append(gross)
            self.direction[now.side]+=1
            self.methods[method]+=1
            self.fees['positive' if fee else 'zero']+=1
            self.fees['total_lamports']+=fee
            assert type(modern) is bool and type(special)is bool
            self.flags['token_2022']+=modern
            self.flags['mayhem']+=special
            self.prior[label]+=1

    def summary(self):
        first=Counter()
        state=Counter()
        pair=Counter()
        for k,(initial,prior) in self.first.items():
            first[prior]+=1
            if initial.ts+960>STOP:
                state['outside']+=1
                assert k not in self.points
            elif k not in self.points:
                state['missing']+=1
            else:
                label,valid,zero,direction=self.points[k]
                state['seen']+=1
                status='eligible' if valid else 'exception'
                band='zero'if zero else 'nonzero'
                pair[(label,status,band,direction)]+=1
                if prior=='usable'and label=='usable'and valid and zero:
                    state['both_usable_zero']+=1
                    state['both_usable_zero_sell']+=direction=='sell'
        assert state['outside']+state['missing']+state['seen']==len(self.first)==len(self.buy)
        links=self.sell|self.buy
        pools=dict(all=len(links),buy=len(self.buy),sell=len(self.sell),both=len(self.buy&self.sell),
                   ordered=len(self.ordered),with_nonzero=len(links&self.positive))
        return dict(pools=pools,txs=len(self.tx),slots=len({x[0]for x in self.tx}),
            side={d:self.direction[d]for d in ('buy','sell')},fees=dict(self.fees),method=dict(self.methods),
            flags=dict(self.flags),sizes={k:stats(self.sizes[k])for k in ('total','buy','sell')},prior=dict(self.prior),
            first=dict(first),later={'|'.join(k):v for k,v in pair.items()},
            follow={k:state[k]for k in ('outside','missing','seen','both_usable_zero','both_usable_zero_sell')})

def collect():
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert digest(HERE/'Plan.md')==PLAN and digest(PRIOR/'october.py')==CODE and digest(PRIOR/'OldRates.json')==METRICS
    sys.path.insert(0,str(PRIOR))
    import october as o
    old=json.loads((PRIOR/'OldRates.json').read_bytes())
    assert old['source']==o.CHECKS
    for key,h in o.CHECKS.items():
        assert digest(o.PAST/key)==h
    sys.addaudithook(o.offline)
    sys.path.insert(0,str(o.PAST))
    import accounting_v2 as past
    assert STOP==past.STOP
    supply=Counter()
    cases=Counter()
    old_rates=Counter()
    modern_rates=Counter()
    a=Observe()
    for row,d in past.feed(supply):
        if past.canon(row,d)!='kept':continue
        x=past.decomposition(row,d)
        rates=d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps
        reason=o.tag(row,d,x,rates)
        cases[reason]+=1
        old_rates[str(sum(rates))]+=1
        if reason=='none':modern_rates[str(sum(rates))]+=1
        after=x['post']
        now=Seen((row.slot,row.idx),row.ts,reason,(d.r1_exact,d.r2_exact+d.r3_exact),
                 (after[0],after[1]+after[2]),rates,row.side)
        a.add(row.pool,now,x['gross'],x['fee'],d.instruction,row.token_2022,row.mayhem)
    assert cases==old['tags'] and old_rates==old['groups']['broad']['rate_counts']
    assert modern_rates==old['groups']['narrow']['rate_counts']
    assert supply['matched']==696032 and sum(a.direction.values())==1304
    return dict(data=METRICS,reader=CODE,plan=PLAN,script=digest(Path(__file__)),broad=sum(cases.values()),
                eligible=cases['none'],summary=a.summary())

if __name__=='__main__':
    mode,h=sys.argv[1:]
    assert mode in ('record','check') and h==digest(Path(__file__))
    form=collect()
    raw=(json.dumps(form,sort_keys=True,indent=2)+'\n').encode()
    out=HERE/'Counts.json'
    if mode=='record' and not out.exists():
        with out.open('xb') as f:
            f.write(raw)
    assert out.read_bytes()==raw
    print(digest(out))
    print(json.dumps(form['summary'],sort_keys=True))
