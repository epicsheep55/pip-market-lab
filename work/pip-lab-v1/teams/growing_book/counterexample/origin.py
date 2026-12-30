"""Independent inventory of the recorded opportunity clock and price outcomes."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
from collections import Counter
import json
import math
import struct
import sys

HERE=Path(__file__).resolve().parent
LEAD=HERE.parent
LAB=LEAD.parent.parent
M=LAB/'teams/five_memory'
PROTOCOL='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
MEMORY='472a9909ec737d0fe129fcd439cb027c08f0b2c487d25748f676b16e5f85637b'
CRITIC='7214408d046ebb001ceabe1af13dc310e69959abc31a10013313d627e0c3533d'
BAR=struct.Struct('<7d')
H=3600
STAGES=('explore','validation','later')
GROUPS=('majors','solana')
ROLES=range(1,13)
TERMS={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
START=8_000_000

def require(condition,message='mismatch'):
    if not condition:
        raise ValueError(message)

def read(path,digest=None):
    require(path==path.resolve() and path.is_relative_to(LAB))
    data=path.read_bytes()
    if digest:
        require(sha256(data).hexdigest()==digest,path.name)
    return data

def fingerprint(p):
    return sha256(read(p)).hexdigest()

def write(file,data):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    path=HERE/file
    require(path==path.resolve() and path.parent==HERE)
    raw=(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    require(read(path)==raw,'preserve original result')
    return fingerprint(path)

def month_start(m):
    return int(datetime.fromisoformat(m+'-01').replace(tzinfo=timezone.utc).timestamp())

def month(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')

def move(m,n):
    year,idx=map(int,m.split('-'))
    y,m0=divmod(12*year+idx-1+n,12)
    return f'{y:04d}-{m0+1:02d}'

def archived_change(amount,ratio,case):
    bps,fee=TERMS[case]
    return math.floor(amount*((10000-bps)/10000)**2*ratio)-amount-2*fee

class Tape:
    def __init__(self,group,manifest):
        def fetch(ext):
            return read(LAB/'inputs'/(group+'.'+ext),manifest[ext])
        props=json.loads(fetch('json'))
        self.binary=fetch('bin')
        self.symbols=props['symbols']
        self.anchor=props['start']
        self.n=props['hours']
        require(props['group']==group and props['sha']==manifest['bin'])
        require(len(self.symbols)==7 and self.n*7*BAR.size==len(self.binary))
        require(self.anchor+H*self.n==props['end'])
    def at(self,t,s):
        k,r=divmod(t-self.anchor,H)
        require(r==0 and 0<=k<self.n)
        return BAR.unpack_from(self.binary,BAR.size*(self.n*self.symbols.index(s)+k))
    def resolve(self,decision,symbol,duration):
        a=decision+H
        end=a+H*duration
        price=self.at(a,symbol)[0]
        if not price:
            return 'no_entry',a,None
        for t in range(a,end+H,H):
            o,_,lo,*_=self.at(t,symbol)
            if not o:
                return 'unpriced',t,None
            if t==end:
                return 'time',t,o/price
            if lo<=.85*price:
                return 'stop',t,min(.85,o/price)
        raise ValueError('missing required outcome')

def load(design):
    read(LEAD/'Plan.md',design)
    read(HERE/'Plan.md',CRITIC)
    proto=json.loads(read(LAB/'protocol.json',PROTOCOL))['data']
    receipts=json.loads(read(LAB/'run01/receipt.json',RECEIPT))
    require(receipts['plan']==PROTOCOL and proto['scenarios']==[[k,*v] for k,v in TERMS.items()])
    replay=json.loads(read(M/'Match.json',MEMORY))
    source=json.loads(read(M/'Coverage.json',replay['inputs']['Coverage.json']))
    require(source['protocol']==PROTOCOL and source['receipt']==RECEIPT and replay['discrepancies']==0)
    require(source['method']==fingerprint(M/'replay.py'))
    require(fingerprint(LAB/'engine/sim.py')==proto['rules']['sim.py'])
    roles={row['worker']:json.loads(read(LAB/f"run01/arm-{row['worker']:02d}.json",row['sha'])) for row in receipts['records']}
    require(set(roles)==set(ROLES))
    inventory={}
    events={}
    for g in GROUPS:
        prices=Tape(g,proto['sources'][g])
        for i in ROLES:
            original=roles[i]
            require(original['arm']==i and original['plan']==PROTOCOL)
            book=original['books'][g]
            duration=book['duration']
            require(duration==proto['hours'][i-1])
            schedules={(r['phase'],r['scenario']):r for r in book['outcomes']}
            for phase in STAGES:
                key=f'{g}/{i:02d}/{phase}'
                history=schedules[phase,'standard']
                start,end=map(month_start,(history['start'],history['end']))
                clip=source['paths'][key]
                require(clip['dates']==[start,end])
                cash=START
                busy=-1
                sales=[]
                gap=None
                counts=Counter()
                for e in clip['events']:
                    d,s=e['decision'],e['symbol']
                    require(start<=d<end and d%(6*H)==0 and d>busy and gap is None)
                    require(e['arm']==i and e['group']==g and d+H*(duration+1)<end)
                    st=min(620_000,(min(cash//10,820_000)-6200)//10_000*10_000)
                    require(st==e['size'] and st>=420_000)
                    kind,seen,ratio=prices.resolve(d,s,duration)
                    require((kind,seen,ratio)==(e['kind'],e['observed'],e['ratio']))
                    counts[kind]+=1
                    if kind in ('time','stop'):
                        money=archived_change(st,ratio,'standard')
                        require(e['closed']==seen and e['net']==money)
                        cash+=money
                        sales.append([d,s,d+H,seen,kind,st,round(ratio,12),money,cash])
                        busy=seen
                    else:
                        require(e['closed'] is None and e['net'] is None)
                        if kind=='unpriced':
                            gap=dict(decision=d,asset=s,entry=d+H,unknown=seen,size=st)
                require(history['trades']==sales and history['unresolved']==gap and history['closed_net']==cash-START)
                require(all(counts[k]==history['audit'].get(k,0) for k in ('time','stop','no_entry','unpriced')))
                sol=next(s for s in prices.symbols if s.startswith('SOLUS'))
                a,b=prices.at(start+H,sol)[0],prices.at(end-H,sol)[0]
                controls={k:archived_change(620_000,b/a,k) if min(a,b)>0 else None for k in TERMS}
                require(all(schedules[phase,k]['hold_sol']==v for k,v in controls.items()))
                inventory[key]=dict(observations=len(clip['events']),counts=dict(counts),start=start,end=end,sol=controls)
                events[g,phase,i]=clip['events']
    return proto,inventory,events
