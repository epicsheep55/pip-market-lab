"""A pure mathematical necessary-condition check, with no runtime or signing imports."""
from fractions import Fraction as F
from decimal import Decimal as D
from dataclasses import dataclass,asdict,replace
from pathlib import Path
from collections import Counter
import hashlib,sys,json,csv,math,itertools,io
BASE=Path(__file__).resolve().parent
HISTORY=BASE.parents[2]/'pip-next-lab/frozen.jsonl'
OLD=BASE.parents[3]/'outputs/Pip-Market-Replay'
REF='679af4e3cacf0a2146c1610c3cbd417b9d0358dc92998fbe4406f9e6d870b2b5'
SERVICE=BASE.parents[2]/'pip-marks'
PROGRAMS={'standard':754475,'extended':767350}
BRIDGE=754475
CASES=('both','token','bridge','reuse')
FIXED=50000
@dataclass(frozen=True)
class Case:
    plan:int=420000        # target millionths of USD
    sol:int=6129           # cents
    rate:int=9998          # $/USDC times 10,000
    equity:int=828         # cents
    fee:int=50000          # entry lamports
    program:str='extended'
    opening:str='both'
def need(cond,why='data'):
    if not cond:raise ValueError(why)
def quote_room(x):
    need(all(type(v)is int for v in (x.plan,x.sol,x.rate,x.equity,x.fee)))
    need(420000<=x.plan<=820000 and 100<=x.sol<=15000 and 9950<=x.rate<=10050 and 420<=x.equity<=828)
    need(x.program in PROGRAMS and x.opening in CASES and 5000<=x.fee<=50000)
    # Dollar amounts in millionths of USD or USDC. 1 lamport costs SOL cents / 100000.
    unit=F(x.sol,100000);r=F(x.rate,10000)
    low=min(F(1),r);high=max(F(1),r)
    cap=min(820000,x.equity*1000)
    minimum=math.ceil(420000/low)
    rent=PROGRAMS[x.program]
    blocked={'both':rent+BRIDGE,'token':rent,'bridge':BRIDGE,'reuse':0}[x.opening]
    first=minimum*high+5050000*unit
    entry=x.fee*unit;exit=FIXED*unit
    def raw_size(reservation):
        maximum=math.floor((cap-(FIXED+reservation)*unit)/high)
        return min(maximum,max(minimum,math.floor(x.plan/r)))
    preliminary=raw_size(5000000)
    reserve=rent+BRIDGE if x.plan>=(preliminary+1)*r else 5000000
    capital=raw_size(reserve)
    per=F(97,100)*low-F(85,100)*high
    stop_min=math.floor((F(85,100)*(blocked*unit+entry)+exit)/per)+1
    data=dict(cap=cap,minimum=minimum,initial=first,lock=blocked*unit,entry=entry,exit=exit,opening_min=stop_min,
              lamports=blocked,maximum_sol=(cap-minimum*high)*100000/5050000)
    if first>cap:return data|dict(state='reserve')
    need(minimum<=capital<=820000)
    debit=capital*high
    cost=debit+(x.fee+blocked)*unit
    mark_limit=capital*low*F(97,100)
    trigger=cost*F(85,100)
    best=mark_limit-exit
    margin=best-trigger
    gas_limit=10000000-x.fee-blocked-1000000-3*50000
    mark_min=trigger+exit
    q95=math.ceil((F(95,100)*debit+entry+exit)/low)
    qstop=math.floor(mark_min/low)+1
    hurdle=(cost+exit)/low
    recover=math.ceil(hurdle)
    positive=math.floor(hurdle)+1
    qnow=max(q95,qstop)
    no_lock=math.ceil((debit+entry+exit)/low)
    gain=math.floor(capital*F(1007,1000))*low-exit-cost
    need(cost<=cap and capital*low>=420000 and capital>=420000 and gas_limit>=0)
    need((margin>0)==(capital>=stop_min))
    need((q95-1)*low-entry-exit<debit*F(95,100)<=q95*low-entry-exit)
    need((qstop-1)*low<=mark_min<qstop*low)
    need((recover-1)*low-exit<cost<=recover*low-exit)
    need((positive-1)*low-exit<=cost<positive*low-exit)
    return data|dict(state='stop' if margin<=0 else'unknown',raw=capital,pre=preliminary,reserve=reserve,
           principal=debit,cost=cost,ceiling=mark_limit,best=best,trigger=trigger,margin=margin,mark_min=mark_min,
           q95=q95,qstop=qstop,qnow=qnow,recover=recover,positive=positive,no_lock=no_lock,after_70bp=gain,
           gas_room=gas_limit)
def exact(x):
    return {k:(str(v.numerator)+'/'+str(v.denominator)if type(v)is F else str(v))for k,v in quote_room(x).items()}
def digest(b):return hashlib.sha256(b).hexdigest()
def paper():
    raw=HISTORY.read_bytes()
    need(digest(raw)==REF and json.loads((OLD/'Checks.json').read_bytes())['reviews']['sha256']==REF)
    models={v['cycle']:v for v in json.loads((OLD/'Models.json').read_bytes())['records']}
    events=[]
    for rawrow in raw.splitlines():
        row=json.loads(rawrow)
        if row.get('approved')is not True:continue
        ix=row['cycle'];m=models[ix];info=m['economics'];e=row['evidence']
        program=next(k for k,l in PROGRAMS.items() if F(str(info['assumed_deposit_usd']))==F(6129,100000*1000000)*(l+BRIDGE))
        rate=F(str(e['quote_usdc_price']))*10000
        need(rate.denominator==1)
        x=Case(plan=e['entry_quote_raw'],rate=int(rate),program=program)
        q=quote_room(x);single=quote_room(replace(x,opening='token'))
        need(m['yes']==row['yes']and x.plan==info['screen']and q['raw']==info['ticket']and q['raw']!=x.plan)
        need((info['required']=='opening stop')==(q['state']=='stop'))
        need(single['state']=='unknown'and info['single']=='fresh size required')
        symbol=m['symbol']
        need(symbol in {'JOB','TAPP','SOLC','Freenet'} and type(m['yes'])is int and type(ix)is int)
        events.append(dict(symbol=symbol,cycle=ix,yes=m['yes'],utc=m['at_utc'],case=asdict(x),
                           screened_resale=e['return_quote_raw'],adjusted=q['raw'],state=q['state']))
    need(len(events)==len(models)==7 and len({e['cycle']for e in events})==7)
    return events

def calibration():
    p=BASE.parents[2]/'pip-eight-evidence'
    counts=Counter()
    for i in [3,4]:
        for s in json.loads((p/f'opening-cost-{i}.json').read_bytes())['rows']:
            if s['kind']!='included':continue
            data=s['data'];hit=data['primary']
            token=next(k for k,l in PROGRAMS.items()if l+BRIDGE==hit['rent'])
            for m,opening in [('primary','both'),('single','token')]:
                model=Case(plan=data['raw'],rate=round(data['rate']*10000),program=token,opening=opening)
                q=quote_room(model);v=data[m]
                need(q['raw']==data['ticket']and q['opening_min']==v['floor'])
                need(abs(float(q['margin']/1e6)-v['margin'])<1e-12)
                need(q['state']=={'blocked':'stop','resize':'unknown'}[v['status']])
                counts[opening,q['state']]+=1
    need(sum(counts.values())==100)
    return counts
if __name__=='__main__':
    for item in paper():
        c=Case(**item['case']);z=quote_room(c)
        print(item['cycle'],item['symbol'],z['state'],z['raw'],z['qnow'],z['recover'],float(z['margin']/1e6))
    print(calibration())
