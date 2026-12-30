"""PIP-470 synthetic hourly witness only. No archive, booking engine or real date."""
from collections import Counter,deque
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
IDEAS=HERE.parents[1]/'ideas/next'
PROTOCOL='e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5'
CALENDAR='9024aba2e51bd267f7e68d351aa324946760ad0c9657eaba2b7a140741ef56af'
FEEDS=('kucoin','binance')
SYMBOLS=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
ARMS=tuple((f,m) for f in FEEDS for m in (0,200))
BLOCK=13*7*24
END=4*BLOCK
DATES=tuple(range(0,END-25,30))
BASE=(100,20000,1000,10,20,1,50)

def pinned():
    assert sha256((IDEAS/'Protocol.md').read_bytes()).hexdigest()==PROTOCOL
    assert sha256((IDEAS.parents[1]/'dataset/next/Prospective.json').read_bytes()).hexdigest()==CALENDAR

def levels(t):
    """A pulse at each multiple of 30. The two synthetic sources have distinct levels."""
    cycle,phase=divmod(t,30)
    if phase in (28,29):
        cycle+=1
    winner=cycle%7
    def basis(i):
        if t>=-2:
            if phase==28 and i!=winner:
                return 102
            if phase==29 and (i-winner)%7<4:
                return 101
            if phase==0 and i==winner:
                return 99
        return 100
    return tuple(D(base*basis(i)*scale)/1000 for scale in (10,11) for i,base in enumerate(BASE))

def frames():
    """Every opening is the last close. All fourteen records are first versions."""
    # Seed the first synthetic opening directly. No pre-warmup bar is needed.
    last=tuple(D(base*scale)/10 for scale in (10,11) for base in BASE)
    for t in range(-168,END):
        current=levels(t)
        close_time=(t+1)*3600
        yield tuple(dict(feed=f,symbol=s,hour=t,publication=close_time+10+j,
                         receipt=close_time+1200+300*j,revision=0,final=True,
                         open=last[j*7+i],low=min(last[j*7+i],current[j*7+i]),close=current[j*7+i])
                    for j,f in enumerate(FEEDS) for i,s in enumerate(SYMBOLS))
        last=current

def expected():
    # Only the D-1 and earlier closes are passed to the selector. No opening or
    # current bar is pulled from the stream before nomination.
    pinned()
    parse=runpy.run_path(str(IDEAS/'residual/custody.py'))['parse']
    choose=runpy.run_path(str(IDEAS/'residual/signal.py'))['choose']
    hist={f:deque(maxlen=168) for f in FEEDS}
    candidates=[]
    reviews=0
    reserved=-1
    for t,frame in enumerate(frames(),-168):
        obs,errors=parse(t,frame)
        assert len(obs)==14 and not errors
        for f in FEEDS:
            hist[f].append(tuple(obs[f,s][2] for s in SYMBOLS))
        d=t+1
        if 0<=d<END and d%6==0:
            reviews+=1
            left,right=(choose(tuple(hist[f])) for f in FEEDS)
            assert left==right
            if d<=reserved:
                continue
            asset,hold=left
            if d+25>=END:
                assert d==8730 and left==(SYMBOLS[(d//30)%7],24)
                continue
            assert d%30==0 and hold==24 and asset==SYMBOLS[(d//30)%7]
            candidates.append((d,asset,hold))
            reserved=d+1+hold
    assert reviews==1456 and tuple(x[0] for x in candidates)==DATES
    assert len(candidates)==291 and len({x[1] for x in candidates})==7
    assert Counter(t//BLOCK for t,_,_ in candidates)=={0:73,1:73,2:73,3:72}
    assert all(a[1]!=b[1] for a,b in zip(candidates,candidates[1:]))
    return candidates

if __name__=='__main__':
    rows=expected()
    print('Synthetic signal capacity',len(rows),rows[0],rows[-1])
