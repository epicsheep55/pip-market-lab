"""Clock-preserving OHLC reader. All numbers use units of 10^-8."""
from array import array
from datetime import datetime,timezone
from hashlib import sha256
import re
SYMBOLS=('JUPUSDT','PYTHUSDT','RAYUSDT')
UNIT=10**8
def utc(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())
START=utc('2024-03-01')
STOP=utc('2026-12-01')
COLUMNS=b'symbol,utc,open,high,low,close'
PRICE=re.compile(rb'[0-9]+(?:\.[0-9]{1,8})?')
INTEGER=re.compile(rb'[0-9]+')
def need(ok,message='bad observation'):
    if not ok:raise ValueError(message)
def price(raw):
    need(PRICE.fullmatch(raw) is not None,'bad price format')
    left,_,right=raw.partition(b'.')
    q=int(left)*UNIT+int(right.ljust(8,b'0'))
    need(0<q<=2**64-1,'price outside input representation')
    return q

class Grid:
    """Four parallel contiguous arrays, zero reserved for an absent bar."""
    __slots__=('o','h','l','c','seen')
    def __init__(self,size):
        self.o,self.h,self.l,self.c=(array('Q',[0])*size for _ in range(4))
        self.seen=0
    def add(self,i,o,h,l,c):
        need(0<l<=o<=h and l<=c<=h,'inconsistent candle')
        need(not self.o[i],'duplicate bar')
        self.o[i],self.h[i],self.l[i],self.c[i]=o,h,l,c
        self.seen+=1
    def __len__(self):return len(self.o)
    def status(self):
        lost=0
        gaps=0
        longest=0
        for x in self.o:
            if x:
                lost=0
            else:
                gaps+=int(not lost)
                lost+=1
                longest=max(lost,longest)
        return dict(received=self.seen,absent=len(self)-self.seen,
                    missing_runs=gaps,max_missing_run=longest)

def ingest(lines,step,*,start=START,stop=STOP,pin=None):
    """Consume bytes once. Blank clock slots never inherit neighboring prices."""
    need(type(step) is int and step>0 and stop>start and (stop-start)%step==0,'clock')
    symbols={s.encode('ascii'):n for n,s in enumerate(SYMBOLS)}
    n=(stop-start)//step
    out=[Grid(n) for _ in SYMBOLS]
    digest=sha256()
    prev=(-1,-1)
    header=False
    for raw in lines:
        need(type(raw) is bytes and 0<len(raw)<=512 and raw.endswith(b'\n')
             and b'\r' not in raw and raw.isascii(),'bad LF ASCII input line')
        digest.update(raw)
        row=raw[:-1]
        if not header:
            need(row==COLUMNS,'wrong schema')
            header=True
            continue
        cells=row.split(b',')
        need(len(cells)==6 and cells[0] in symbols,'unexpected instrument')
        j=symbols[cells[0]]
        need(INTEGER.fullmatch(cells[1]) is not None,'bad UTC')
        stamp=int(cells[1])
        need(start<=stamp<stop and not (stamp-start)%step,'time outside observation grid')
        i=(stamp-start)//step
        need(prev<(j,i),'input not strictly ordered')
        prev=(j,i)
        out[j].add(i,*map(price,cells[2:]))
    need(header,'no header')
    got=digest.hexdigest()
    need(pin is None or got==pin,'source digest mismatch')
    return dict(zip(SYMBOLS,out,strict=True)),got
