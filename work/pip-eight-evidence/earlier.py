"""Post-specification parser for old archives with internally invalid exchange rows.
Every digest is checked. Invalid, duplicate or empty bars are gaps, never imputed.
"""
from __future__ import annotations
import io,zipfile,csv,httpx,math,sys,time
from pathlib import Path
from collections import Counter
from datetime import date
import spot,native as n,older
from native import ok
EARLY=older.EARLY
def read_month(m,raw,sig):
    file=f'SOLUSDT-5m-{m}.zip'
    ok(len(raw)<2_000_000 and sig.split()==[spot.sha(raw),file],'old series checksum')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        ok(len(z.filelist)==1 and z.filelist[0].filename==file[:-4]+'.csv' and z.filelist[0].file_size<4_000_000,'monthly attachment')
        rows=list(csv.reader(z.read(z.filelist[0]).decode('ascii').splitlines()))
    ok(all(len(r)==12 for r in rows),'column change')
    seen=Counter(x[0]for x in rows)
    begin=spot.slot(spot.month(m));end=spot.slot(spot.plus(spot.month(m)))
    q={};bad=[]
    for r in rows:
        ms,finish=int(r[0]),int(r[6])
        lo=ms//1000
        a,h,l,c,v,dol=map(float,r[1:6]+[r[7]])
        if (ms%300000!=0 or not begin<=lo<end or finish!=ms+299999 or seen[r[0]]!=1
            or not all(math.isfinite(x)for x in (a,h,l,c,v,dol))
            or not (0<l<=min(a,c)<=max(a,c)<=h and min(v,dol)>=0)):
            bad.append(ms);continue
        if min(v,dol)>0 and int(r[8])>0:
            ok(lo not in q,'duplicate time');q[lo]=(a,h,l,c,dol)
    ok(len(bad)<=40 and len(q)>1000,'broad corruption')
    return q,bad,len(rows)
def one(m,client=None):
    ok(date(2020,10,1)<=spot.month(m)<=date(2024,12,1),'dates')
    file='SOLUSDT-5m-'+m+'.zip'
    p=EARLY/file;sig=EARLY/(file+'.CHECKSUM')
    ok(p.resolve()==p and sig.resolve()==sig,'path')
    if p.is_file()and sig.is_file():q,bad,nrows=read_month(m,p.read_bytes(),sig.read_text('ascii'))
    else:
        ok(client and not p.exists()and not sig.exists(),'missing month')
        def get(suffix,size):
            time.sleep(.95)
            with client.stream('GET',spot.ROOT_URL+'SOLUSDT/5m/'+file+suffix)as z:
                z.raise_for_status();buf=bytearray()
                for chunk in z.iter_bytes(16384):
                    buf.extend(chunk);ok(len(buf)<size,'data size')
                return bytes(buf)
        sign=get('.CHECKSUM',210).decode('ascii');raw=get('',2_000_000)
        q,bad,nrows=read_month(m,raw,sign)
        with p.open('xb')as f:f.write(raw)
        with sig.open('x',encoding='ascii',newline='\n')as f:f.write(sign)
    return q,dict(check=spot.sha(p.read_bytes()),rows=nrows,verified=len(q),bad=bad)
def months():return spot.months('2020-10','2024-12')
def load():
    link=n.read('historical-index.json')
    b={}
    for m in months():
        q,r=one(m);ok(link[m]==r,'old files changed');b.update(q)
    return b
if __name__=='__main__':
    index={}
    with httpx.Client(timeout=18,trust_env=False,follow_redirects=False)as c:
        for m in months():
            try:
                q,r=one(m,c)
                print(m,len(q),'excluded malformed',len(r['bad']),flush=True)
                index[m]=r
            except httpx.HTTPStatusError as e:
                print('status',m,e.response.status_code);raise SystemExit(2)
            except httpx.HTTPError as e:print(type(e).__name__);raise SystemExit(3)
    print(n.write('historical-index.json',index))
