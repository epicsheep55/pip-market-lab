"""PIP-189 independent reconstruction. Round 1 archives and Python standard library only."""
from collections import Counter,defaultdict
from datetime import UTC,datetime
from pathlib import Path
import hashlib,json,math,struct,sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
ORIGINAL='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
START=8000000
H=3600
RATES={'standard':(.998,3100),'higher':(.995,6200)}

def check(ok,msg):
    if not ok: raise ValueError(msg)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def bound(path,expected):
    data=(LAB/path).read_bytes()
    check(sha(data)==expected,'wrong file '+path)
    return data

def timepoint(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())

def ticket(equity,free,charge):
    for micro in range(620000,419999,-10000):
        cost=micro+2*charge
        if cost<=free and 10*cost<=equity and cost<=820000:
            return micro
    return None

def settle(stake,mode,ratio):
    retention,fee=RATES[mode]
    received=math.floor(stake*(retention**2)*ratio)-fee
    return received-stake-fee

def liquidation(stamp,entry,date_price,op,lo):
    if op<=0: return 'gap',None
    if stamp==entry+24*H: return 'time',op/date_price
    if lo<=.85*date_price: return 'stop',min(.85,op/date_price)
    return None,None

def vote(symbols,features,sentiment):
    """Compute all twelve ballots without importing the original engine."""
    by_symbol={s:v for s,v in zip(symbols,features,strict=True) if v is not None}
    slots=[{} for _ in range(12)]
    n=len(by_symbol)
    if n<4: return [None]*12
    breadth=sum(v[2]>0 for v in by_symbol.values())/n
    for sym,row in by_symbol.items():
        one,six,day,short,week,breakout,activity,buy,noise,rsi,_,z,fast,previous,_=row
        if day>0 and six>0:
            slots[0][sym]=day
            if breadth>=.60:
                slots[10][sym]=day
        if one>0:
            if week>0 and six<-.015:
                slots[1][sym]=-six
            if day<0 and sentiment is not None and sentiment<=35:
                slots[7][sym]=-day
        if breakout>0:
            if activity>1.25: slots[2][sym]=breakout
            if noise<.004 and activity>1.5 and buy>.5:
                slots[11][sym]=breakout/(noise+.0001)
        if buy>.54 and activity>=1.2 and six>0:
            slots[3][sym]=buy
        if week>0:
            if day>=0 and sym[:-4] in ('SOL','ETH','BTC','BNB'):
                slots[4][sym]=week
            if short>0: slots[9][sym]=week+short/2
        if activity>=2 and .005<six<.1: slots[5][sym]=activity
        if .5<rsi<.8 and previous<=0<fast: slots[6][sym]=fast
        if rsi<.4 and z<=-1.75:
            slots[8][sym]=-z
            if z<-1.75 and breadth<=.4: slots[10][sym]=-z
    return [min(group,key=lambda s:(-group[s],s),default=None) for group in slots]

class Tape:
    def __init__(self,group,sources):
        self.group=group
        path='inputs/'+group+'.'
        meta=json.loads(bound(path+'json',sources['json']))
        self.start=meta['start']
        self.end=meta['end']
        self.length=meta['hours']
        self.symbols=tuple(meta['symbols'])
        self.sol=next(s for s in self.symbols if s[:-4]=='SOL')
        check(self.end-self.start==self.length*H and list(self.symbols)==sorted(self.symbols)
              and len(self.symbols)==7 and meta['sha']==sources['bin'],'input metadata')
        self.raw=bound(path+'bin',sources['bin'])
        check(len(self.raw)==self.length*7*56,'hourly bar dimensions')
        self.ballots={}
        self.signals={}
        features=bound(path+'jsonl',sources['jsonl'])
        for i,line in zip(range(168,self.length,6),features.splitlines(),strict=True):
            index,mood,rows=json.loads(line)
            check(index==i and len(rows)==7,'feature order')
            live=[v for v in rows if v is not None]
            breadth=sum(v[2]>0 for v in live)/len(live) if live else None
            picks=vote(self.symbols,rows,mood)
            self.ballots[self.start+i*H]=(picks,breadth)
            self.signals[self.start+i*H]=[self.start+i*H,len(live),sum(v[2]>0 for v in live),
                                         mood is None,picks]
    def prices(self,symbol,t):
        i,delta=divmod(t-self.start,H)
        check(not delta and 0<=i<self.length,'price outside hourly range')
        offset=(self.symbols.index(symbol)*self.length+i)*56
        p,_,lo=struct.unpack_from('<ddd',self.raw,offset)
        return p,lo

def archive():
    data=json.loads(bound('protocol.json',ORIGINAL))['data']
    for name in ('rules.py','sim.py','tape.py'):
        bound('engine/'+name,data['rules'][name])
    return data

def retain(name,contents):
    path=HERE/name
    if not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(contents,fp,sort_keys=True,separators=(',',':'),allow_nan=False)
            fp.write('\n')
    check(json.loads(path.read_bytes())==contents,name+' differs from retained output')
    return sha(path.read_bytes())

def plurality(options,minimum=1):
    frequencies=Counter(s for s in options if s)
    winner=min(frequencies,key=lambda s:(-frequencies[s],s),default=None)
    return winner if winner and frequencies[winner]>=minimum else None

def nominations(ballot,held):
    original,breadth=ballot
    available=[s if s not in held else None for s in original]
    adaptive=available[10]
    if adaptive:
        check(breadth is not None and (breadth<=.4 or breadth>=.6),'adaptive branch')
    trend=[available[j-1] for j in (1,5,7,10)]
    pullback=[available[j-1] for j in (2,8,9)]
    activity=[available[j-1] for j in (3,4,6,12)]
    if adaptive:
        (trend if breadth>=.6 else pullback).append(adaptive)
    by_family=[plurality(options) for options in (trend,pullback,activity)]
    return available,by_family,plurality(by_family,2),plurality(available,2)


def lock(name,payload,create=False):
    path=HERE/name
    if create and not path.exists():
        retain(name,dict(utc=datetime.now(UTC).isoformat(),bound=payload))
    check(json.loads(path.read_bytes())['bound']==payload,'seal '+name)
    return sha(path.read_bytes())

def tied(options):
    counts=Counter(x for x in options if x)
    peak=max(counts.values(),default=0)
    return peak,sum(v==peak for v in counts.values())>=2

def proposal(ballot,held,policy,t,end,equity,reserve,fee,frozen):
    eligible,choices,family,raw=nominations(ballot,held)
    # Attribute each available rule exactly once, preserving the original breadth.
    groups=['trend','pullback','activity','activity','trend','activity','trend','pullback',
            'pullback','trend','trend' if ballot[1] is not None and ballot[1]>=.6 else 'pullback',
            'activity']
    partitions=[[s for s,g in zip(eligible,groups,strict=True) if g==group]
                for group in ('trend','pullback','activity')]
    check([plurality(a) for a in partitions]==choices,'family membership')
    ties=[tied(a)[1] for a in partitions]
    top,count=plurality(eligible),tied(eligible)
    proposed=family if policy=='family' else raw
    size=None
    if frozen: status='frozen'
    elif t+25*H>=end: status='late'
    elif len(held)>=3: status='full'
    elif not proposed: status='quiet'
    else:
        size=ticket(equity,equity-reserve,fee)
        status='ordered' if size else 'budget'
    return [t,sorted(held),choices,ties,top,count[0],count[1],proposed,status,size]

def sol_net(tape,left,right,mode):
    initial=tape.prices(tape.sol,left+H)[0]
    final=tape.prices(tape.sol,right-H)[0]
    return settle(620000,mode,final/initial) if initial>0 and final>0 else None

def account(tape,left,right,mode,policy):
    check(left%(6*H)==0 and right%(6*H)==0 and policy in ('family','raw'),'time or policy')
    fee=RATES[mode][1]
    settled=START
    reserved=0
    held={}
    basis={}
    closed={}
    attempts=[]
    reviews=[]
    lost=set()
    for t in range(left,right,6*H):
        # Account state includes everything still held after t minus one hour.
        check(reserved==sum(r[2]+2*fee for r in held.values()),'reservation carry')
        decision=proposal(tape.ballots[t],held,policy,t,right,settled,reserved,fee,bool(lost))
        reviews.append(decision)
        pending=None
        if decision[-2]=='ordered':
            symbol,size=decision[7],decision[-1]
            check(symbol not in held and len(held)<3 and settled-reserved>=size+2*fee,'reserve')
            reserved+=size+2*fee
            pending=[t,symbol,size,None,None,None]
            attempts.append(pending)
        # Process a bounded six-hour interval ending before the next review.
        for hour in range(t,t+6*H,H):
            if pending is not None and hour==t+H:
                _,symbol,size,*_=pending
                fill=tape.prices(symbol,hour)[0]
                if fill<=0:
                    pending[3:]=['no_entry',hour,None]
                    reserved-=size+2*fee
                else:
                    held[symbol]=pending
                    basis[symbol]=fill
                pending=None
            sales=[]
            for symbol,attempt in held.items():
                if symbol in lost:
                    continue
                d,_,size,*_=attempt
                entry=d+H
                opening,low=tape.prices(symbol,hour)
                reason,ratio=liquidation(hour,entry,basis[symbol],opening,low)
                if reason=='gap':
                    attempt[3:]=['exit_missing' if hour==entry+24*H else 'held_missing',hour,None]
                    lost.add(symbol)
                elif reason:
                    net=settle(size,mode,ratio)
                    attempt[3:]=[reason,hour,net]
                    closed[d]=ratio
                    sales.append(symbol)
            if lost and pending is not None:
                check(hour==t,'cancel before fill')
                pending[3:]=['frozen_pending',hour,None]
                reserved-=pending[2]+2*fee
                pending=None
            # A batch is settled only after all positions in this hour have been examined.
            settled+=sum(held[s][5] for s in sales)
            reserved-=sum(held[s][2]+2*fee for s in sales)
            for symbol in sales:
                del held[symbol],basis[symbol]
            check(0<=reserved<=settled and len(held)<=3,'cash/holdings')
        check(pending is None,'pending across grid interval')
    check(set(held)==lost and reserved==sum(r[2]+2*fee for r in held.values()),'terminal basis')
    prices=[r[5] for r in attempts if r[5] is not None]
    bought=sum(r[3] not in ('no_entry','frozen_pending') for r in attempts)
    check(settled==START+sum(prices) and bought==len(prices)+len(lost),'sale balance')
    check(all(r[3] is not None and r[4] is not None for r in attempts),'attempt status')
    peak=max(prices,default=None)
    net=settled-START if not lost else None
    result=dict(settled=settled,reserved=reserved,available=settled-reserved,net=net,
                unresolved=bool(lost),bought=bought,sold=len(prices),wins=sum(v>0 for v in prices),
                stops=sum(r[3]=='stop' for r in attempts),fees=fee*(bought+len(prices)),best=peak,
                without_best=net-max(0,peak) if not lost and peak is not None else None,
                sol=sol_net(tape,left,right,mode),reviews=reviews,positions=attempts)
    return result,closed

def fixed_higher(attempts,ratios):
    """Reprice a fixed standard calendar using a second cash ledger."""
    fee=RATES['higher'][1]
    cash=START
    count=0
    missing=min(((r[4],r[0]) for r in attempts if r[5] is None),default=None)
    settlements=defaultdict(list)
    openings={r[0]:r for r in attempts}
    for r in attempts:
        if r[5] is not None:
            settlements[r[4]].append(r)
    held={}
    times=set(openings).union(settlements)
    if missing: times.add(missing[0])
    for stamp in sorted(times):
        if missing and stamp==missing[0]:
            return dict(net=None,reason='missing',decision=missing[1],sales=count)
        if stamp in openings:
            size=openings[stamp][2]
            reserved=sum(held.values())
            need=size+2*fee
            if need*10>cash or need>820000 or need>cash-reserved:
                return dict(net=None,reason='budget',decision=stamp,sales=count)
            held[stamp]=need
        for d,_,size,_,_,_ in settlements.get(stamp,[]):
            check(held.pop(d)==size+2*fee,'higher-cost reservation')
            cash+=settle(size,'higher',ratios[d])
            count+=1
    check(not held and count==len(attempts),'fixed higher closure')
    return dict(net=cash-START,reason=None,decision=None,sales=count)

def seal(create):
    import runpy
    archive()
    plan='17c49f9ca83633bdc53f443bc34110895c229a683cb4ac5ca9ec99ac2498b71e'
    schema='b7c04743e831369c476647060e54f611002429f1b7203da7d42d0b11895e51cd'
    bound('teams/family_pool/Plan.md',plan)
    bound('teams/family_pool/Schema.md',schema)
    tests=runpy.run_path(str(HERE/'synthetic.py'))['exercise'](globals())
    files={n:sha((HERE/n).read_bytes()) for n in ('Design.md','synthetic.py','pooled.py')}
    check(len(tests)==len(set(tests))>=50,'synthetic suite')
    return lock('Frozen.json',dict(archive=ORIGINAL,plan=plan,schema=schema,sources=files,
                                    checks=tests),create)

def execute():
    original=archive()
    signals={}
    accounts={}
    fixed={}
    extras={}
    for group in ('majors','solana'):
        tape=Tape(group,original['sources'][group])
        for j,period in enumerate(('validation','later'),1):
            start,end=map(timepoint,original['periods'][group][j:j+2])
            key=group+'|'+period
            signals[key]=[tape.signals[t] for t in range(start,end,6*H)]
            extras[key]=dict(sol_gaps=sum(tape.prices(tape.sol,t)[0]<=0
                                           for t in range(start+H,end,H)),raw_movement={})
            for tag in RATES:
                for kind in ('family','raw'):
                    label=key+'|'+tag+'|'+kind
                    record,ratios=account(tape,start,end,tag,kind)
                    accounts[label]=record
                    gross=sum(math.floor(a[2]*round(ratios[a[0]],12))-a[2]
                              for a in record['positions'] if a[5] is not None)
                    extras[key]['raw_movement'][label]=dict(gross=gross,
                                friction=gross-(record['settled']-START))
                    if tag=='standard':
                        fixed[key+'|'+kind]=fixed_higher(record['positions'],ratios)
    check((len(signals),len(accounts),len(fixed))==(4,16,8),'case count')
    return {'Signals.json':signals,'Accounts.json':accounts,'Fixed.json':fixed,'Diagnostics.json':extras}

def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
          sys.dont_write_bytecode,'use Python 3.12 -I -S -B')
    check(sys.argv[1:] in (['seal'],['score']),'use seal or score')
    receipt=seal(sys.argv[1]=='seal')
    if sys.argv[1]=='seal':
        print(receipt)
        return
    output=execute()
    check(seal(False)==receipt,'seal drift')
    result={n:retain(n,obj) for n,obj in output.items()}
    print(lock('Receipt.json',dict(method=receipt,results=result),True),result)

if __name__=='__main__':
    main()


