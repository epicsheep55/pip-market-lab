"""Predeclared paired resampling of settled months. No trading and no price pulls."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
from random import Random
import json,sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
INPUTS=(LAB/'channel_trial'/'Paths.json',LAB/'teams'/'channel_replay'/'Paths.json')
PLAN='59dd546b00b1a242fa376770f21434a0c8826b7f56a248e8280f2b4dafb17c9a'
COSTS=['standard','ceiling','stress','existing','free']
def sh(data):return sha256(data).hexdigest()
def body(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def keep(target,data,allow):
    b=body(data)
    if allow and not target.exists():
        with target.open('xb')as g:g.write(b)
    assert target.read_bytes()==b
    return sh(b)

def accumulate(row):
    assert row['unresolved']is False and type(row['cash'])is int
    sums=[0]*32
    count=[0]*32
    prev=None
    for asset,decision,opened,exited,why,cost,proceeds,change in row['ledger']:
        assert type(exited)is int and all(type(k)is int for k in (cost,proceeds,change))
        assert decision<opened<exited and (prev is None or decision>prev)
        assert proceeds-cost==change
        dt=datetime.fromtimestamp(exited,timezone.utc)
        pos=(dt.year-2024)*12+dt.month-4
        assert 0<=pos<32
        sums[pos]+=change
        count[pos]+=1
        prev=exited
    assert sum(sums)==row['cash']-8000000 and sum(count)==row['sales']
    return sums,count

def starts():
    r=Random(19)
    return bytes(r.randrange(32) for j in range(80000))

def blocks(s):
    assert len(s)==32
    x=s+s[:3]
    return [sum(x[i:i+4])for i in range(32)]

def stats(c,h,cc,hc,draw):
    cb=blocks(c)
    hb=blocks(h)
    assert len(draw)==80000 and max(draw)==31
    pos=wins=both=hp=ties=0
    comp={k:[] for k in ('channel','hold','difference')}
    for left in range(0,len(draw),8):
        seq=draw[left:left+8]
        a=sum(cb[i]for i in seq)
        b=sum(hb[i]for i in seq)
        pos+=a>0
        hp+=b>0
        wins+=a>b
        both+=a>max(b,0)
        ties+=a==b
        comp['channel'].append(a)
        comp['hold'].append(b)
        comp['difference'].append(a-b)
    for k,a in comp.items():
        v=sorted(a)
        comp[k]=[v[499],v[4999],v[9499]]
    wins_fixed=sum(cb[i]>max(0,hb[i])for i in range(29))
    wins_drop=sum(sum(c)-cb[i]>max(0,sum(h)-hb[i])for i in range(0,32,4))
    assert both<=min(pos,wins) and wins+ties<=10000
    return dict(channel=c,hold=h,channel_count=cc,hold_count=hc,positive=pos,wins=wins,both=both,
                hold_positive=hp,ties=ties,windows=wins_fixed,delete_block=wins_drop,quantiles=comp)

def checks():
    assert __debug__ and sys.version_info[:2]==(3,12) and sh((HERE/'Plan.md').read_bytes())==PLAN
    d=starts()
    assert len(d)==80000 and sh(d)=='9ecf6b8f5cfe76c150f7ee15df91ec43e039626758f3e7d70b655d08a0d7698d'
    assert blocks(list(range(32)))[-3:]==[90,62,34]
    z=[0]*32
    a=stats(z,z,z,z,d)
    assert (a['ties'],a['both'],a['positive'],a['windows'],a['delete_block'])==(10000,0,0,0,0)
    b=stats([1]*32,[-1]*32,[1]*32,[1]*32,d)
    assert b['wins']==b['both']==10000 and b['windows']==29 and b['delete_block']==8
    assert b['quantiles']['difference']==[64,64,64]
    y=stats([-1]*32,[-2]*32,[1]*32,[1]*32,d)
    assert y['wins']==10000 and y['both']==0
    a=stats([5]+[0]*31,[0]*32,[1]+[0]*31,[0]*32,d)
    assert a['windows']==1 and a['delete_block']==7
    stamp=int(datetime(2024,5,1,tzinfo=timezone.utc).timestamp())
    r=dict(ledger=[['example',stamp-7200,stamp-3600,stamp,'channel',610000,620000,10000]],
           sales=1,unresolved=False,cash=8010000)
    sums,counts=accumulate(r)
    assert sums[:2]==[0,10000] and counts[:2]==[0,1]
    for k,v in [('cash',8000000),('sales',0),('unresolved',True)]:
        try:accumulate({**r,k:v})
        except AssertionError:pass
        else:raise AssertionError('negative check')
    return d

def score(draw,pins):
    assert len(pins)==2
    files=[]
    for path,h in zip(INPUTS,pins,strict=True):
        assert path.resolve()==path
        b=path.read_bytes()
        assert sh(b)==h
        rows=json.loads(b)
        assert len(rows)==120
        files.append(rows)
    assert body(files[0])==body(files[1])
    data=files[0]
    result={}
    for cost in COSTS:
        c,cc=accumulate(data[f'channel|full|{cost}|none'])
        h,hc=accumulate(data[f'hold|full|{cost}|none'])
        result[cost]=stats(c,h,cc,hc,draw)
    return dict(starts_sha256=sh(draw),cases=result)

if __name__=='__main__':
    mode,*args=sys.argv[1:]
    assert mode in ('tests','run','verify')
    draws=checks()
    seal=keep(HERE/'Design.json',dict(plan=PLAN,source=sh(Path(__file__).read_bytes()),seed=19,starts=sh(draws)),mode=='tests')
    print(seal,sh(draws))
    if mode!='tests':
        assert args[0]==seal and len(args)==3
        output=score(draws,args[1:])
        chk=keep(HERE/'Comparison.json',output,mode=='run')
        print(chk)
        v=output['cases']['standard']
        print({k:z for k,z in v.items() if not isinstance(z,list)})
        keep(HERE/'Provenance.json',dict(ledgers=args[1:],hash=chk,design=seal),mode=='run')
