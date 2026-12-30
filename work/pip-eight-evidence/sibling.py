"""Alternate public spot pricing only. Freeze existing proposals, never fill a USDC hole."""
from __future__ import annotations
import time,sys,math,httpx
from pathlib import Path
from collections import Counter
import native as n
import rotate as r
import spot
from native import ok,ROOT,sha,read,S,L,U
SYMS=('JUP','BONK','WIF','PYTH','RAY','ORCA')
PERIODS=('dev','a','b','ab')
MODES=('primary','direct')
MONTHS=tuple(spot.months('2025-01','2026-11'))
DIR=ROOT/'sibling-archive'
LOCK='sibling-lock.json'
def keyfiles():
    return ['Sibling.md','sibling.py','test_sibling.py','rotation-choice.json','sealed.json','rotate.py','native.py','spot.py','basket.py','universe.json']+['rotation-'+p+'.json'for p in PERIODS]
def prior():
    ok(SYMS==r.COINS and r.verify()['index']==5,'changed list or rank')
    return n.hashes(keyfiles())
def seal():
    ok(not DIR.exists()and not (ROOT/LOCK).exists(),'already started')
    print(n.write(LOCK,dict(at=time.time(),files=prior())))
def validate():
    ok(read(LOCK)['files']==prior(),'study changed')
def safe_pair(k,m):
    ok(k in SYMS and m in MONTHS,'symbol or date')
    return k+'USDT'
def month(k,m,session=None):
    symbol=safe_pair(k,m)
    old_root,old_list=spot.FOLDER,spot.SPOT
    ok(DIR.resolve()==DIR,'wrong path')
    try:
        spot.FOLDER=DIR
        spot.SPOT=(symbol,)
        return spot.spool(symbol,m,session)
    finally:
        spot.SPOT=old_list;spot.FOLDER=old_root
def get():
    validate()
    DIR.mkdir(exist_ok=True)
    checks={}
    with httpx.Client(timeout=15,trust_env=False,follow_redirects=False)as client:
        for k in SYMS:
            for m in MONTHS:
                file=DIR/(safe_pair(k,m)+'-5m-'+m+'.zip')
                absent=file.with_suffix('.missing')
                ok(absent.resolve()==absent and not(absent.exists()and file.exists()),'ambiguous archive')
                cached=absent.exists()or file.exists()
                try:
                    if absent.exists():
                        ok(absent.read_bytes()==b'404','marker')
                        checks[file.name]=None
                    else:
                        bars=month(k,m,client)
                        checks[file.name]=[sha(file.read_bytes()),len(bars)]
                except httpx.HTTPStatusError as e:
                    print('public archive response',k,m,e.response.status_code,flush=True)
                    if e.response.status_code!=404:return 2
                    with absent.open('xb')as f:f.write(b'404')
                    checks[file.name]=None
                except httpx.HTTPError as e:
                    print('unavailable',k,m,type(e).__name__,flush=True)
                    return 3
                if not cached:time.sleep(.5)
            print(k,sum(b[1]for a,b in checks.items()if a.startswith(k+'USDT-')and b),'prints',flush=True)
    print(n.write('sibling-index.json',checks))
    return 0
def schedule(x,p):
    lo,hi=n.bounds(p)
    ok(x['names']==list(r.WATCH) and x['coins']==list(SYMS) and (x['lo'],x['hi'])==(lo,hi),'changed time')
    ok([t for t,_,_ in x['schedule']]==list(range(lo,hi-n.T-6*S,n.D)),'changed clock')
    for t,signals,count in x['schedule']:
        ok(len(signals)==7 and all(k in SYMS or k is None for k in signals),'proposals')
        ok(0<=count<=6 and (count>=3 or not any(signals)),'coverage')
    return x['schedule']
def data():
    d=read('sibling-index.json')
    ok(set(d)=={safe_pair(k,m)+'-5m-'+m+'.zip'for k in SYMS for m in MONTHS},'unexpected universe')
    q={k:{}for k in SYMS+('SOL',)} # constant gas price only, no SOL market candles
    for k in SYMS:
        for m in MONTHS:
            file=DIR/(safe_pair(k,m)+'-5m-'+m+'.zip')
            if d[file.name]is None:
                ok(file.with_suffix('.missing').read_bytes()==b'404'and not file.exists(),'missing flag')
                continue
            bars=month(k,m)
            ok([sha(file.read_bytes()),len(bars)]==d[file.name],'wrong history')
            q[k].update(bars)
    return q
def audit(row,m,lo,hi,sched,i):
    # Independently reconcile integer quantities, fee count, account deposits and chronology.
    own=set();last=lo-1;gas=10000000;cash=7387100
    allowed={(t,v[i])for t,v,c in sched}
    stressed=0
    for x in row['trades']:
        t,k=x['signal'],x['ticker']
        ok((t,k)in allowed and t>last and x['buy']==t+S and x['buy']<x['sell']<=hi,'invalid proposal')
        rent=r.SPL*(int(not own and m.bridge)+int(k not in own))
        fee=m.fee*(len(x['legs'])+1)
        ok(rent==x['hold_lamports']and fee==x['paid'] and 420000<=x['principal']<=820000,'cost')
        cap=min(.82,(cash/U+gas/L*r.SOL0)/10)
        ok(x['principal']/U+(rent+m.fee)*r.SOL0/L<=cap+1e-9 and cap+1e-9>=.42+.00505*r.SOL0,'budget')
        ok(x['raw']==sum(s['raw']for s in x['legs'])and x['return_raw']==sum(s['out']for s in x['legs']),'imbalance')
        own.add(k);last=x['sell']
        gas-=rent+fee;cash+=x['return_raw']-x['principal']
        ok(x['gas']==gas>=1000000 and x['cash']==cash>=0,'insolvent')
        stressed+=sum(y['out']*99//100 for y in x['legs'])-x['principal']
    if row['incomplete']:
        ok(row['net']is None and row['stress']is None and row['incomplete']['entry']>last,'unresolved exit')
    else:
        net=(cash-7387100)/U+(gas-10000000)*r.SOL0/L
        ok(abs(row['net']-net)<1e-9 and abs(row['stress']-(stressed/U+(gas-10000000)*r.SOL0/L))<1e-9,'net')
    return True
def run():
    validate()
    q=data()
    results={}
    for p in PERIODS:
        x=read('rotation-'+p+'.json')
        sched=schedule(x,p);lo,hi=n.bounds(p)
        freq={k:sum(lo<=j<hi for j in q[k])for k in SYMS}
        trials=[]
        for i,title in enumerate(r.WATCH):
            rec=dict(name=title)
            for mode in MODES:
                m=r.COST[mode]
                row=r.run_book(q,sched,lo,hi,i,m)
                audit(row,m,lo,hi,sched,i)
                rec[mode]=row
            y=rec['primary']
            if not y['incomplete']:rec['interval']=n.ci(y['trades'],lo,hi)
            trials.append(rec)
            print(p,title,[(rec[z]['n'],None if rec[z]['incomplete']else round(rec[z]['net'],5))for z in MODES],flush=True)
        results[p]=dict(lo=lo,hi=hi,source=n.sha(n.dump(sched)),available=freq,possible=(hi-lo)//S,table=trials)
    print(n.write('sibling-results.json',dict(periods=results,selection=5,files=n.hashes([LOCK,'sibling-index.json']))))
if __name__=='__main__':
    sys.exit({'seal':seal,'get':get,'run':run}[sys.argv[1]]())

