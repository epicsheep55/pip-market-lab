"""PIP-132. Reprice each actual start on its original ex-ante eligible set."""
from array import array
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
PROTO='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
H=3600
INITIAL=8_000_000
FIXED=3100
NAMES=dict(majors=('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT'),
           solana=('BONKUSDC','JUPUSDC','ORCAUSDC','PYTHUSDC','RAYUSDC','SOLUSDC','WIFUSDC'))
DATES={'majors':('2026-02','2026-08'),'solana':('2026-06','2026-12')}
HOURS=(24,12,24,12,48,12,24,24,12,96,24,24)
MONEY=('gross','net')
MEANS=('including','excluding')


def ensure(b,why):
    if not b:
        raise ValueError('PIP-132 '+why)


def runtime():
    ensure(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
           and sys.dont_write_bytecode and not sys.flags.optimize,'Python 3.12 -I -S -B')


def pin(raw):
    return sha256(raw).hexdigest()


def encode(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def save(name,obj):
    p=HERE/name
    buf=encode(obj)
    if not p.exists():
        with p.open('xb') as stream:
            stream.write(buf)
    ensure(p.read_bytes()==buf,'evidence changed '+name)
    return pin(buf)


def source(name,checksum):
    file=LAB/name
    ensure(file.resolve()==file and 0<file.stat().st_size<10_000_000,'source path')
    raw=file.read_bytes()
    ensure(pin(raw)==checksum,'input checksum '+name)
    return raw


def bindings():
    plan=json.loads(source('protocol.json',PROTO))['data']
    rec=json.loads(source('run01/receipt.json',RECEIPT))
    ensure(rec['plan']==PROTO and tuple(plan['hours'])==HOURS and plan['start']==INITIAL,'original specification')
    ensure(plan['scenarios'][0]==['standard',20,3100],'standard charges')
    files={'protocol.json':PROTO,'run01/receipt.json':RECEIPT,'Study.md':plan['spec'],
           'run01/outcomes.json':rec['digest']}
    for code in ('rules.py','features.py','tape.py','sim.py'):
        files['engine/'+code]=plan['rules'][code]
    ensure(sorted(r['worker'] for r in rec['records'])==list(range(1,13)),'archives')
    for row in rec['records']:
        files[f"run01/arm-{row['worker']:02}.json"]=row['sha']
    for grp in NAMES:
        ensure(tuple(plan['periods'][grp][-2:])==DATES[grp],'window')
        for ext in ('json','jsonl','bin'):
            files[f'inputs/{grp}.{ext}']=plan['sources'][grp][ext]
    for f,k in files.items():
        source(f,k)
    return files


def utc(ym):
    return int(datetime.fromisoformat(ym+'-01').replace(tzinfo=timezone.utc).timestamp())


def load_books(files):
    master=json.loads(source('run01/outcomes.json',files['run01/outcomes.json']))
    wanted={(r['group'],r['id']):r for r in master if r['scenario']=='standard' and r['phase']=='later'}
    ensure(len(master)==216 and len(wanted)==24,'later full inventory')
    done={}
    held=[]
    for arm in range(1,13):
        key=f'run01/arm-{arm:02}.json'
        archive=json.loads(source(key,files[key]))
        ensure(archive['plan']==PROTO and archive['arm']==arm,'arm pin')
        for group in NAMES:
            head=archive['books'][group]
            ensure(head['duration']==HOURS[arm-1] and head['id']==arm,'planned duration')
            book,=(r for r in head['outcomes'] if r['phase']=='later' and r['scenario']=='standard')
            original=wanted[group,arm]
            ensure({k:v for k,v in book.items() if k!='trades'}==original,'stored summary')
            ensure((book['start'],book['end'])==DATES[group] and (book['bps'],book['fee'])==(20,FIXED),'scope')
            ensure(len(book['trades'])==book['n'],'recorded count')
            if book['unresolved'] is not None:
                ensure(book['net'] is None,'unpriced original')
                held.append(dict(group=group,id=arm,label=head['label'],closed_before_gap=book['n']))
            else:
                ensure(book['net']==book['closed_net'],'closed original')
                done[group,arm]=(head['label'],book)
    ensure(len(done)==19 and len(held)==5 and sum(q['n'] for _,q in done.values())==1255,'requested cohort')
    return done,held


class Market:
    """Source float64 read in column blocks without the original engine."""
    def __init__(self,group,files):
        load=lambda ext:source(f'inputs/{group}.'+ext,files[f'inputs/{group}.'+ext])
        header=json.loads(load('json'))
        self.syms=tuple(header['symbols'])
        self.group=group
        self.start=header['start']
        self.n=header['hours']
        self.beg=(utc(DATES[group][0])-self.start)//H
        self.end=(utc(DATES[group][1])-self.start)//H
        ensure(self.syms==NAMES[group] and self.n==self.end==(header['end']-self.start)//H,'tape shape')
        ensure(header['group']==group and header['sha']==files[f'inputs/{group}.bin'],'header')
        raw=array('d')
        raw.frombytes(load('bin'))
        if sys.byteorder!='little':
            raw.byteswap()
        ensure(len(raw)==7*7*self.n and raw.itemsize==8,'hourly dimensions')
        self.by_symbol={}
        for j,symbol in enumerate(self.syms):
            lo=7*self.n*j
            hi=lo+7*self.n
            columns=tuple(raw[lo+k:hi:7] for k in range(7))
            unavailable=[0]
            for q in zip(*columns,strict=True):
                o,h,l,c,v,n,t=q
                ensure(all(math.isfinite(z) for z in q),'nonfinite')
                ensure(not any(q) or (0<l<=min(o,c)<=max(o,c)<=h and min(v,n)>0 and n.is_integer()
                                     and 0<=t<=v),'hourly constraints')
                unavailable.append(unavailable[-1]+int(c<=0))
            self.by_symbol[symbol]=(columns[0],columns[2],columns[4],unavailable)
        self.flags={}
        self.width=Counter()
        self.checked_masks=0
        steps=0
        for i,line in enumerate(load('jsonl').splitlines()):
            at,mood,values=json.loads(line)
            ensure(at==168+6*i and at<self.n and len(values)==7,'decision grid')
            steps+=1
            if self.beg<=at<self.end:
                names=[]
                for symbol,z in zip(self.syms,values,strict=True):
                    _,_,vol,absent=self.by_symbol[symbol]
                    valid=(absent[at]==absent[at-168] and sum(vol[at-6:at])>0 and sum(vol[at-30:at-6])>0)
                    ensure(valid==(z is not None),'predecision eligibility mask')
                    self.checked_masks+=1
                    if valid:
                        ensure(len(z)==15 and all(math.isfinite(x) for x in z),'feature row')
                        names.append(symbol)
                self.width[len(names)]+=1
                self.flags[at]=(tuple(names),mood,values)
        ensure(steps==len(range(168,self.n,6)) and list(self.flags)==list(range(self.beg,self.end,6)),'decision completeness')


def leg(opens,lows,entry,duration):
    """Return the original stop/time outcome. Availability never changes membership."""
    first=opens[entry]
    if first<=0:
        return 'no_entry',entry,None
    final=entry+duration
    for t in range(entry,final):
        if opens[t]<=0:
            return 'held_missing',t,None
        if lows[t]<=first*0.85:
            return 'stop',t,min(opens[t]/first,0.85)
    if opens[final]<=0:
        return 'exit_missing',final,None
    return 'time',final,opens[final]/first


def values(ticket,ratio):
    gross=math.floor(ticket*round(ratio,12))-ticket
    net=math.floor((ticket*(0.998**2))*ratio)-ticket-6200
    return gross,net


def rank(arm,names,mood,features,syms):
    """Cross-check recorded signal selection. This function cannot narrow the match universe."""
    if len(names)<4:
        return None
    breadth=sum(f[2]>0 for f in features if f is not None)/len(names)
    options=[]
    for s,z in zip(syms,features,strict=True):
        if z is None:
            continue
        hour,six,day,three,week,over,ratio,flow,noise,rsi,_,standard,trend,prior,_=z
        mark=None
        if arm==1 or (arm==11 and breadth>=0.6):
            if min(day,six)>0:
                mark=day
        elif arm==2 and week>0 and six< -0.015 and hour>0:
            mark=-six
        elif arm==3 and over>0 and ratio>1.25:
            mark=over
        elif arm==4 and flow>0.54 and ratio>=1.2 and six>0:
            mark=flow
        elif arm==5 and s[:-4] in ('BNB','BTC','ETH','SOL') and week>0 and day>=0:
            mark=week
        elif arm==6 and ratio>=2 and 0.005<six<0.10:
            mark=ratio
        elif arm==7 and 0.5<rsi<0.8 and prior<=0<trend:
            mark=trend
        elif arm==8 and mood is not None and mood<=35 and day<0<hour:
            mark=-day
        elif arm==9 and standard<=-1.75 and rsi<0.4:
            mark=-standard
        elif arm==10 and week>0 and three>0:
            mark=week+three/2
        elif arm==11 and breadth<=0.4 and standard< -1.75 and rsi<0.4:
            mark=-standard
        elif arm==12 and noise<0.004 and ratio>1.5 and over>0 and flow>0.5:
            mark=over/(noise+0.0001)
        if mark is not None:
            options.append((-mark,s))
    return min(options)[1] if options else None


def price(market,d,name,hours,ticket):
    opens,lows=market.by_symbol[name][:2]
    why,at,ratio=leg(opens,lows,d+1,hours)
    q=dict(symbol=name,reason=why,at=market.start+at*H,gross=None,net=None)
    if ratio is not None:
        q['gross'],q['net']=values(ticket,ratio)
    return q,ratio


def replay(market,arm,book):
    end_at=-1
    hours=HOURS[arm-1]
    expected=book['trades']
    rows=[]
    cash=INITIAL
    counts=Counter()
    mark=lambda hour:market.start+hour*H
    for d,(eligible,mood,z) in market.flags.items():
        counts['reviews']+=1
        chosen=rank(arm,eligible,mood,z,market.syms)
        if chosen is None:
            continue
        counts['signals']+=1
        if d<=end_at:
            counts['overlap']+=1
            continue
        if d+1+hours>=market.end:
            counts['window_end']+=1
            continue
        ticket=min(620000,((min(cash//10,820000)-6200)//10000)*10000)
        if ticket<420000:
            counts['too_small']+=1
            continue
        pick,ratio=price(market,d,chosen,hours,ticket)
        counts[pick['reason']]+=1
        if pick['reason']=='no_entry':
            continue
        ensure(ratio is not None,'selected unpriced on resolved account')
        end_at=(pick['at']-market.start)//H
        cash+=pick['net']
        k=len(rows)
        actual=[mark(d),chosen,mark(d+1),pick['at'],pick['reason'],ticket,round(ratio,12),pick['net'],cash]
        ensure(k<len(expected) and actual==expected[k],'recorded trade '+str((market.group,arm,k)))
        # Every alternative uses the same actual entry hour and original planned hold.
        peers=[price(market,d,s,hours,ticket)[0] for s in eligible]
        ensure(len(peers)>=4 and peers.count(pick)==1,'picked within non-null set')
        later=expected[k+1][0] if k+1<len(expected) else None
        rows.append(dict(group=market.group,id=arm,ordinal=k+1,decision=mark(d),entry=mark(d+1),
                         selected=chosen,ticket=ticket,planned_hours=hours,alternatives=peers,
                         comparable=all(p['net'] is not None for p in peers),next_actual=later))
    ensure(len(rows)==book['n'] and cash-INITIAL==book['net'] and dict(counts)==book['audit'],
           'original path totals '+str((market.group,arm)))
    original=[next(v for v in row['alternatives'] if v['symbol']==row['selected']) for row in rows]
    ensure(sum(v['gross']-v['net'] for v in original)==book['cost_total'],'original costs')
    ensure(sum(v['net']>0 for v in original)==book['wins'],'original wins')
    return rows
