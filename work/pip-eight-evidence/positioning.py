"""Funding rate history is an input, never a position or income. Offline except 'archive'."""
from pathlib import Path
from collections import Counter
from decimal import Decimal as F
import httpx, time,io,csv,zipfile,sys
import native as n, spot, macro
from native import S,H,T,D,ROOT,ok
M=ROOT/'funding-archive'
PREFIX='https://data.binance.vision/data/futures/um/monthly/fundingRate/SOLUSDT/'
NAMES=['Negative funding','Nonnegative funding','All rebounds']
MONTHS=list(spot.months('2020-12','2026-11'))
def parse(m,name,data,sign):
    ok(len(data)<40_000 and sign.split()==[n.sha(data),name],'checksum')
    with zipfile.ZipFile(io.BytesIO(data))as z:
        ok(len(z.filelist)==1 and z.filelist[0].filename==name[:-4]+'.csv'and z.filelist[0].file_size<90_000,'member')
        lines=list(csv.reader(z.read(z.filelist[0]).decode('ascii').splitlines()))
    ok(lines and lines[0]==['calc_time','funding_interval_hours','last_funding_rate'],'format')
    lo=spot.slot(spot.month(m));hi=spot.slot(spot.plus(spot.month(m)))
    out={};bad=set()
    for t,i,r in lines[1:]:
        ms=int(t)
        divisor=1000000 if ms>=10**15 else 1000
        at=ms//divisor
        slot=at//H*H;rate=F(r);stride=int(i)
        if (not lo<=slot<hi or ms>=divisor*(slot+S) or slot in out or
           not rate.is_finite() or abs(rate)>1 or not 0<stride<=24):
            bad.add(slot)
        else:out[slot]=(at,stride,rate)
    for k in bad:out.pop(k,None)
    return out,dict(m=m,bad=len(bad),rows=len(lines)-1,usable=len(out),sha=n.sha(data))
def month(m,client=None):
    ok(m in MONTHS,'calendar')
    name='SOLUSDT-fundingRate-'+m+'.zip'
    f=M/name;sig=M/(name+'.CHECKSUM')
    ok(f.resolve()==f and sig.resolve()==sig,'location')
    if f.is_file()and sig.is_file():return parse(m,name,f.read_bytes(),sig.read_text('ascii'))
    ok(client is not None and not f.exists()and not sig.exists(),'missing')
    def get(suff,limit):
        time.sleep(1.65)
        with client.stream('GET',PREFIX+name+suff)as r:
            r.raise_for_status();b=bytearray()
            for chunk in r.iter_bytes(8192):
                b.extend(chunk);ok(len(b)<=limit,'limit')
            return bytes(b)
    try:d=get('.CHECKSUM',220).decode('ascii')
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code==404:return {},dict(m=m,status=404)
        raise
    a=get('',40000)
    x=parse(m,name,a,d)
    with f.open('xb')as w:w.write(a)
    with sig.open('x',encoding='ascii',newline='\n')as w:w.write(d)
    return x
def hashes():return n.hashes(['Positioning.md','positioning.py','macro-plan.json','macro.py','native.py','Protocol.md'])
def guard():
    mp=n.read('positioning-lock.json')
    ok(mp['files']==hashes(),'price study definition')
def archive():
    guard();M.mkdir(exist_ok=True)
    index=[]
    with httpx.Client(timeout=15,trust_env=False,follow_redirects=False)as c:
        for j,m in enumerate(MONTHS):
            try:q,d=month(m,c)
            except httpx.HTTPStatusError as e:print('status',m,e.response.status_code);return 2
            except httpx.HTTPError as e:print('connection',m,type(e).__name__);return 3
            index.append(d)
            if not j%12 or not len(q):print(m,len(q),'verified records',flush=True)
    print(n.write('funding-archive-index.json',index));return 0
def regime(z,t):
    ok((t-H)%(8*H)==0,'decision clock')
    s=boundary=t-H;rate=F(0)
    while s>boundary-D:
        if s not in z:return None
        paid,stride,r=z[s]
        if not s<=paid<s+S<=t or not 0<stride<=24:return None
        rate+=r
        s-=stride*H
    if s!=boundary-D:return None
    return rate
def calendar(q,r,lo,hi):
    ticks=[[]for i in NAMES];counts=Counter()
    for t in range(lo+H,hi-T-S+1,8*H):
        counts['clocks']+=1
        z=regime(r,t)
        if z is None:counts['missing rate']+=1;continue
        if any(k not in q for k in range(t-7*D-S,t,S)):counts['price gap']+=1;continue
        if q[t-S][4]<500:counts['low volume']+=1;continue
        counts['eligible']+=1
        if q[t-S][3]>q[t-6*H-S][3]<q[t-D-S][3]:
            ticks[0 if z<0 else 1].append(t);ticks[2].append(t)
    ok(sorted(ticks[0]+ticks[1])==ticks[2],'arms')
    return ticks,dict(counts)
def run():
    guard();z={};index=n.read('funding-archive-index.json')
    ok([j['m']for j in index]==MONTHS,'months')
    for src in index:
        if src.get('status')==404:continue
        q,d=month(src['m']);ok(d==src and not(set(q)&z.keys()),'changed archive')
        z.update(q)
    doc=dict(names=NAMES,records=len(z),periods={})
    for p in ('2021','2022','2023','2024','dev','a','b','ab'):
        data,lo,hi=macro.series(p)
        ticks,counts=calendar(data,z,lo,hi)
        rows=[]
        for clocks in ticks:
            c={k:macro.replay(data,clocks,lo,hi,fr)for k,fr in macro.FR.items()}
            c['interval']=None if c['primary']['missing']else n.ci(c['primary']['trades'],lo,hi)
            c['candidates']=len(clocks)
            rows.append(c)
        doc['periods'][p]=dict(lo=lo,hi=hi,cases=rows,coverage=counts)
        print(p,counts.get('eligible',0),counts['clocks'],[(v['primary']['n'],round(v['primary']['net'],4)
            if v['primary']['net']is not None else None)for v in rows],flush=True)
        del data
    print(n.write('positioning-results.json',doc))
if __name__=='__main__':
    if sys.argv[1]=='seal':print(n.write('positioning-lock.json',dict(files=hashes(),at=time.time())))
    elif sys.argv[1]=='archive':sys.exit(archive())
    elif sys.argv[1]=='run':run()

