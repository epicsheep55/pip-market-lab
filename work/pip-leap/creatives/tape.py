"""Read only the 21 captured public hourly Binance USDT slices. No exchange or app code."""
from datetime import datetime,timezone
from pathlib import Path
from collections import namedtuple
from decimal import Decimal as D
from statistics import median
import hashlib, json, math
ROOT=Path(__file__).resolve().parent
SRC=ROOT.parents[1]/'pip-market-qa'/'prior'
NAMES='BNB BTC ETH SOL TAO XRP ZEC'.split()
B=namedtuple('Bar','t o h l c q')
A={a:[] for a in NAMES}
CHECK={}
for a in NAMES:
    for key in (1787763600,1791363600,1794963600):
        p=SRC/f'{key}-{a}.json'
        buf=p.read_bytes()
        CHECK[p.name]=hashlib.sha256(buf).hexdigest()
        doc=json.loads(buf)
        pars=doc['parameters']
        assert doc['key']==p.stem and pars['symbol']==a+'USDT' and pars['interval']=='1h'
        assert len(doc['bars'])==pars['limit'] and pars['startTime']==1000*key
        for i,x in enumerate(doc['bars']):
            assert len(x)==12 and x[0]==(key+i*3600)*1000 and x[6]==x[0]+3599999
            b=B(x[0]//1000,*map(float,x[1:5]),float(x[7]))
            assert all(math.isfinite(v) and v>0 for v in b) and float(x[5])>0 and x[8]>0
            assert b.l<=min(b.o,b.c)<=max(b.o,b.c)<=b.h
            assert b.t==1787763600+3600*len(A[a])
            A[a].append(b)
N=len(A['BTC'])
assert all(len(s)==N==2907 for s in A.values())
def utc(i):return datetime.fromtimestamp(A['BTC'][i].t,tz=timezone.utc).strftime('%Y-%m-%d %H:%M')
def c(a,i):return A[a][i].c
def op(a,i):return A[a][i].o
def ret(a,i,h):return c(a,i)/c(a,i-h)-1
def priorhi(a,i,h):return max(b.h for b in A[a][i-h:i])
def priorlo(a,i,h):return min(b.l for b in A[a][i-h:i])
def sma(a,i,h):return math.fsum(x.c for x in A[a][i-h+1:i+1])/h
def gate(i):return c('BTC',i)>sma('BTC',i,200)>sma('BTC',i-24,200)
def pick14(v,i):
    if v==1:
        if A['BTC'][i].t%86400!=23*3600:return
        scores={a:ret(a,i,24) for a in NAMES}
        a=max(scores,key=scores.get)
        if scores[a]>=.05 and sum(x>0 for x in scores.values())>=5:return a
    if v==4 and gate(i):
        for a in NAMES:
            if c(a,i)>priorhi(a,i,48):return a
def exit14(v,a,i,j):
    if v==1:return A[a][j].t%86400==23*3600 and (ret(a,j,24)<0 or j-i>=72)
    if v==4:return not gate(j) or c(a,j)<priorlo(a,j,24)
START=223
LAST=N-1
S=.723662
G=.9680325452380952
F=.006129
if __name__=='__main__':
    print(utc(START+1),utc(LAST))
    for v in (1,4):
        i=START
        z=[]
        while i<LAST-1:
            a=pick14(v,i)
            if not a:
                i+=1
                continue
            j=i+1
            while j<LAST-1 and not exit14(v,a,i,j):j+=1
            r=op(a,j+1)/op(a,i+1)
            z.append(r)
            print(v,a,utc(i+1),utc(j+1),round(r-1,5),j==LAST-1)
            i=j+1+(23 if v==1 else 0)
        print(v,len(z),sum(S*(r-1) for r in z),sum(S*(.998*r-1) for r in z),sum(S*(G*r-1)-F for r in z))
