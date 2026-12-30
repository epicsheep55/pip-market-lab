"""Fixed, synthetic external observations and response times for discovery tests."""
from pathlib import Path
import json,gzip,hashlib,sys
D=Path(__file__).resolve().parent
PLAN='ce7161475d6438e5c2856294c72fc59f61452d4db06d55a61242b4a846ddfdcc'
FRAMES=120
WORLDS=24
CLOCK=1800000000
def check(b,reason='bad sequence'):
    if not b:raise ValueError(reason)
def digest(p):
    check(p.resolve()==p)
    with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def body(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def fixed(p,b):
    check(p.resolve()==p)
    if p.exists():check(p.read_bytes()==b,'cannot replace recorded evidence')
    else:
        with p.open('xb')as f:f.write(b)
def choice(w,t,i,k,mod):
    seed=f'Pip Queue 1|{w}|{t}|{i}|{k}'.encode('ascii')
    return int.from_bytes(hashlib.sha256(seed).digest()[:4],'big')%mod
def opportunity(w,t,i):
    count=(4,7,10)[w%3]
    pump=i<count
    # Activity switches each 10 minutes. Some attractive markets are structurally outside coverage.
    featured=(t//20+w)%12
    lead=(i==featured or i==10 and t%20<12)
    weak=(i==(w+t//15)%count or choice(w,t//4,i,1,13)==0)
    direct=(i+w)%3==0
    if i==0 and 29<=t<77:direct=not direct
    if i==2 and 40<=t<47:return None
    if i==3 and 88<=t<91:return None
    issuer=i//2
    if i==1 and t>=68:issuer=8
    if i==5 and t>=79:issuer=9
    revision=(int(i==1 and t>=68)+int(i==5 and t>=79)
       +int(i==0 and t>=29)+int(i==0 and t>=77)+int(i==4 and t>=34))
    clash=i==4 and t==33
    fail=(choice(w,t,i,2,23)==0 or i==10 and t==50)
    delayed=(w//3)%2==1
    response=choice(w,t,i,3,9)+2+(12 if delayed else 0)
    age=choice(w,t,i,4,26)
    if (i+t+w)%10==4:age=90
    if (i*5+t+w)%19==1:age=91
    if (i+2*t+w)%31==8:age=120
    if (i*4+t+w)%67==2:age=121
    if (i+7*t+w)%73==6:age=-3
    if 53<=t<56 and pump:age=93
    if (i+t+w)%17==11:age=83
    surge=(lead or choice(w,t//3,i,5,3)==0)
    # No success field can become a live ballot or authorize an action.
    proposal=dict(i=i,venue='pumpswap'if pump else 'raydium',direct=direct,issuer=issuer,
        revision=revision,program=int(i==7 and t>=58),age=age,
        buys=103 if weak else 14+choice(w,t,i,6,5),sells=4 if weak else 12,
        volume=28000+4200*(i==10) if lead else 3500+choice(w,t,i,7,3000),
        surge=surge,momentum=choice(w,t,i,8,28)-2,depth=35000+choice(w,t//6,i,9,140000),
        rejected=choice(w,t//4,i,10,27)==0,
        apparent_risk=choice(w,t//3,i,11,33)==0,
        price=50000+270*i+12*t+choice(w,t,i,12,50))
    # These response facts are held separately until the charged attempt finishes.
    result=dict(lag=response,drop=fail,revision=clash,proof=choice(w,t,i,13,6)!=0,
            safety=choice(w,t//4,i,14,5)!=0,route=choice(w,t,i,15,4)!=(1 if direct else 0),
            severity=int(i==1 and t==65 or i==6 and t==72),
            late=int(i==0 and t==85))
    return [proposal,result]
def frame(w,t):
    entries=[opportunity(w,t,i)for i in range(12)]
    entries=[r for r in entries if r]
    cut=(t+7*w)%len(entries)
    entries=entries[cut:]+entries[:cut]
    return dict(world=w,cycle=t+1,clock=CLOCK+30*t,offers=[r[0]for r in entries],
        replies={str(r[0]['i']):r[1]for r in entries},
        notice=([3]if t==28 else[5]if t==79 else[]),
        retry=((t//7+w)%12 if t%7==4 else None))
def generate():
    check(digest(D/'Sequences.md')==PLAN)
    archive=D/'worlds.ndjson.gz'
    raw=b''.join(body(frame(w,t))for w in range(WORLDS)for t in range(FRAMES))
    fixed(archive,gzip.compress(raw,mtime=0))
    seal=dict(plan=PLAN,inputs=digest(archive),rows=FRAMES*WORLDS,
              raw=hashlib.sha256(raw).hexdigest(),
              sources={n:digest(D/n)for n in ['tape.py','stress.py','offline/data/feeds.py']})
    fixed(D/'tape-lock.json',body(seal))
    print(digest(D/'tape-lock.json'),seal['rows'],seal['inputs'],len(raw),archive.stat().st_size)
if __name__=='__main__' and sys.argv[1:]==['freeze']:generate()
