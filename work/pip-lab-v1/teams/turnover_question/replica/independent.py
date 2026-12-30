"""PIP-184. Independent hourly replay from frozen binary tapes. No project imports."""
from collections import Counter
from datetime import UTC,datetime
from pathlib import Path
from array import array
from typing import NamedTuple
import csv,hashlib,io,json,math,struct,sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
SEED=8_000_000
COSTS={'standard':(20,3100),'stress':(50,6200)}
DATES={'majors':('2025-08','2026-02','2026-08'),'solana':('2025-12','2026-06','2026-12')}
ROOT={
 'teams/agent_debate/README.md':'ce08e0a38fe429f1512b4e55cf8611baf3af0365d69b907c6b7829e926dbc515',
 'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
 'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
 'run01/arm-01.json':'578902a8db752800e18145418855d3659805de7a040b030f732563be7b63e445',
}
def need(condition,note):
    if not condition: raise AssertionError(note)

def equal(actual,expected,note):
    if type(actual)!=type(expected) or actual!=expected:
        raise AssertionError(f'{note}: {str(actual)[:240]} vs {str(expected)[:240]}')

def encode(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')

def digest(data):return hashlib.sha256(data).hexdigest()
def read(p):
    need(p.resolve()==p and p.is_file() and p.is_relative_to(LAB),'input')
    return p.read_bytes()

def publish(name,b,record):
    p=HERE/name
    need(p.parent==HERE and p.resolve()==p,'file')
    if record:
        with p.open('xb') as out:out.write(b)
    equal(digest(read(p)),digest(b),name)
    return digest(b)

def verify_inputs():
    equal(sys.version_info[:2],(3,12),'runtime')
    for key,value in ROOT.items():equal(digest(read(LAB/key)),value,key)
    design=json.loads(read(LAB/'protocol.json'))['data']
    receipt=json.loads(read(LAB/'run01/receipt.json'))
    equal(receipt['plan'],ROOT['protocol.json'],'round one')
    equal(receipt['records'][0]['sha'],ROOT['run01/arm-01.json'],'frozen first book')
    equal(design['arms'][0],'Momentum','rule')
    equal(design['hours'][0],24,'duration')
    equal(design['start'],SEED,'principal')
    equal(design['scenarios'][:2],[[k,*v] for k,v in COSTS.items()],'costs')
    equal({k:tuple(v[1:]) for k,v in design['periods'].items()},DATES,'splits')
    sources={f'inputs/{k}.{ext}':h for k,q in design['sources'].items() for ext,h in q.items()}
    sources.update({'engine/'+n:h for n,h in design['rules'].items()})
    sources['Study.md']=design['spec']
    for name,h in sources.items():equal(digest(read(LAB/name)),h,name)
    return ROOT|sources

def stamp(s):return int(datetime.fromisoformat(s+'-01').replace(tzinfo=UTC).timestamp())

class Decision(NamedTuple):
    ready:tuple
    passing:tuple
    winner:str
    quotes6:float
    quotes24:float
    @property
    def weak(self):return bool(self.winner) and 4*self.quotes6<self.quotes24

def ranking(tape,hour,check=None):
    ready=[]
    winners=[]
    for j,(asset,(o,l,c,q)) in enumerate(tape.items()):
        valid=min(c[hour-168:hour])>0
        recent=sum(q[hour-6:hour])
        previous=sum(q[hour-30:hour-6])
        valid=valid and min(recent,previous)>0
        if check is not None: equal(check[j] is not None,valid,'feature coverage')
        if not valid: continue
        ready.append(asset)
        ret6=c[hour-1]/c[hour-7]-1.
        ret24=c[hour-1]/c[hour-25]-1.
        if check is not None: equal([ret6,ret24,4*recent/previous],[check[j][1],check[j][2],check[j][6]],'feature reproduction')
        if min(ret6,ret24)>0:
            winners.append((-ret24,asset,recent,previous))
    winners.sort()
    passing=tuple(s for _,s,*rest in winners)
    if len(ready)<4 or not winners:
        return Decision(tuple(ready),passing,'',0.,0.)
    _,asset,recent,previous=winners[0]
    return Decision(tuple(ready),passing,asset,recent,previous)

class Tape:
    def __init__(self,group):
        self.group=group
        info=json.loads(read(LAB/f'inputs/{group}.json'))
        self.epoch=info['start']
        self.hours=info['hours']
        self.bars={}
        n=self.hours
        body=read(LAB/f'inputs/{group}.bin')
        equal(len(body),7*56*n,'tape shape')
        equal(digest(body),info['sha'],'tape identity')
        for j,name in enumerate(info['symbols']):
            data=memoryview(body)[j*56*n:(j+1)*56*n]
            daily=[array('d') for _ in range(4)]
            for opening,_,minimum,close,turnover,_,_ in struct.iter_unpack('<7d',data):
                daily[0].append(opening)
                daily[1].append(minimum)
                daily[2].append(close)
                daily[3].append(turnover)
            self.bars[name]=daily
        self.signals={}
        with (LAB/f'inputs/{group}.jsonl').open('rb') as archive:
            for j,line in enumerate(archive):
                hour,_,saved=json.loads(line)
                equal(hour,168+6*j,'chronology')
                self.signals[hour]=ranking(self.bars,hour,saved)
        equal(len(self.signals),len(range(168,n,6)),'signal coverage')
        self.sol=next(name for name in self.bars if name[:3]=='SOL')
    def t(self,h):return self.epoch+3600*h
    def h(self,date):return (stamp(date)-self.epoch)//3600

def stake(cash,flat):
    units=(min(820000,cash//10)-flat-flat)//10000
    return 10000*min(units,62) if units>=42 else 0

def pnl(amount,factor,rate,flat):
    retention=(10000-rate)/10000
    return int(amount*(retention**2)*factor)-amount-flat-flat

def replay(tape,begin,finish,charges,turnover=False):
    """Decision before current hour. Buy next hour. Process stops after pending entry activates."""
    bp,flat=charges
    balance=top=SEED
    draw=0
    held=queued=gap=None
    ledger=[]
    state={}
    audit=Counter()
    trades_detail=[]
    for h in range(begin,finish):
        if h%6==0:
            signal=tape.signals[h]
            target=signal.winner
            audit['reviews']+=1
            if target:audit['signals']+=1
            if not target:
                action='quorum' if len(signal.ready)<4 else 'none'
            elif held:
                audit['overlap']+=1
                action='held'
            elif h+25>=finish:
                audit['window_end']+=1
                action='late'
            elif not (size:=stake(balance,flat)):
                audit['too_small']+=1
                action='small'
            elif turnover and signal.weak:
                action='reject'
            else:
                queued=(h+1,target,size)
                action='order'
            state[h]=action
        if queued and h==queued[0]:
            buy,symbol,principal=queued
            queued=None
            opening=tape.bars[symbol][0][h]
            if opening:
                need(held is None and principal+2*flat<=min(balance//10,820000),'admission')
                held=(buy,symbol,principal,opening)
            else:
                audit['no_entry']+=1
                state[buy-1]='no_entry'
        if held:
            buy,symbol,principal,opening=held
            op,low=tape.bars[symbol][:2]
            if not op[h]:
                audit['unpriced']+=1
                gap=dict(asset=symbol,entry=tape.t(buy),decision=tape.t(buy-1),size=principal,unknown=tape.t(h))
                state[buy-1]='unpriced'
                break
            if h==buy+24:
                why='time'
                ratio=op[h]/opening
            elif low[h]<=opening*.85:
                why='stop'
                ratio=min(op[h]/opening,.85)
            else:continue
            audit[why]+=1
            change=pnl(principal,ratio,bp,flat)
            raw=int(principal*ratio)-principal
            balance+=change
            top=max(balance,top)
            draw=max(draw,top-balance)
            ledger.append([tape.t(buy-1),symbol,tape.t(buy),tape.t(h),why,principal,round(ratio,12),change,balance])
            trades_detail.append((raw,raw-change,principal+flat,principal+flat+change,ratio))
            state[buy-1]='buy'
            held=None
    values=[e[7] for e in ledger]
    equal(sum(values),balance-SEED,'settled change')
    sol=tape.bars[tape.sol][0]
    hold=pnl(620000,sol[finish-1]/sol[begin+1],bp,flat) if sol[begin+1] and sol[finish-1] else None
    original=dict(n=len(ledger),wins=sum(p>0 for p in values),flat=values.count(0),
                  net=None if gap else sum(values),closed_net=sum(values),draw=draw,
                  without_best=sum(values)-max(values) if len(values)>1 else None,
                  cost_total=sum(int(x[5]*x[6])-x[5]-x[7] for x in ledger),hold_sol=hold,
                  audit=dict(audit),unresolved=gap,trades=ledger)
    return original,state,trades_detail

def prior(tapes):
    original=json.loads(read(LAB/'run01/arm-01.json'))
    equal(original['plan'],ROOT['protocol.json'],'prior study')
    records=[]
    for name,tape in tapes.items():
        old=original['books'][name]['outcomes']
        for j,period in enumerate(('validation','later')):
            left,right=DATES[name][j:j+2]
            for scenario,fees in COSTS.items():
                archived=next(x for x in old if x['phase']==period and x['scenario']==scenario)
                result,state,detail=replay(tape,tape.h(left),tape.h(right),fees)
                result.update(group=name,id=1,start=left,end=right,phase=period,scenario=scenario,bps=fees[0],fee=fees[1])
                for key in archived: equal(result[key],archived[key],(name,period,scenario,key))
                equal(encode(result),encode(archived),'original bytes')
                records.append(dict(group=name,phase=period,scenario=scenario,n=result['n'],net=result['net'],
                              closed=result['closed_net'],original_case_sha256=digest(encode(result)),
                              gross_difference_from_rounding=sum(q[1] for q in detail)-result['cost_total']))
    equal(len(records),8,'baseline coverage')
    return records

if __name__=='__main__':
    pins=verify_inputs()
    tapes={g:Tape(g) for g in DATES}
    data=dict(sources=pins,code=digest(read(Path(__file__).resolve())),baselines=prior(tapes))
    print(data['baselines'])
    print(publish('Baseline.json',encode(data),sys.argv[1:]==['record']))

