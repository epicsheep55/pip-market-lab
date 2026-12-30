"""Bounded public spot-price archive download. No credentials or exchange accounts."""
from __future__ import annotations
from pathlib import Path
from datetime import date,datetime,timezone,timedelta
import time,io,zipfile,hashlib,math,sys,json,csv,os
import httpx
ROOT=Path(__file__).resolve().parent
FOLDER=ROOT/'candles'
ROOT_URL="https://data.binance.vision/data/spot/monthly/klines/"
SPOT=("SOLUSDC","BTCUSDC")
def ok(x,message):
    if not x:raise ValueError(message)
def sha(b):return hashlib.sha256(b).hexdigest()
def month(a):
    return date.fromisoformat(a+'-01')
def plus(d):
    return (d.replace(day=28)+timedelta(days=5)).replace(day=1)
def slot(d):return int(datetime(d.year,d.month,d.day,tzinfo=timezone.utc).timestamp())
def filename(ticker,s):
    ok(ticker in SPOT and date(2024,10,1)<=month(s)<=date(2026,11,1),'range')
    return f'{ticker}-5m-{s}.zip'
def validated(data,digest,file):
    ok(len(data)<2_000_000 and digest.split()==[sha(data),file],'checksum')
    s=file.split('-5m-')[1][:7];first=month(s)
    units=1_000 if first.year<2025 else 1_000_000
    lo=slot(first);hi=slot(plus(first))
    ok(hi<time.time(),'unfinished month')
    with zipfile.ZipFile(io.BytesIO(data))as z:
        ok(len(z.filelist)==1 and z.filelist[0].filename==file[:-4]+'.csv'
           and z.filelist[0].file_size<4_000_000,'unexpected archive')
        lines=z.read(z.filelist[0]).decode('ascii').splitlines()
    bars={}
    for row in csv.reader(lines):
        ok(len(row)==12,'columns')
        t,rem=divmod(int(row[0]),units)
        ok(not rem and t%300==0 and lo<=t<hi and t not in bars and int(row[6])==(t+300)*units-1,'time')
        a,h,l,c,v,usd=map(float,row[1:6]+[row[7]])
        ok(all(map(math.isfinite,(a,h,l,c,v,usd))) and 0<l<=min(a,c)<=max(a,c)<=h and min(v,usd)>=0,'invalid bar')
        if v>0 and usd>0 and int(row[8])>0:
            bars[t]=(a,h,l,c,usd)
    ok(0<len(bars)<=((hi-lo)//300),'no trades')
    return bars
def spool(ticker,s,net=None):
    file=filename(ticker,s)
    path=FOLDER/file
    sig=FOLDER/(file+'.CHECKSUM')
    ok(path.resolve()==path and sig.resolve()==sig,'path')
    if path.is_file()and sig.is_file():
        return validated(path.read_bytes(),sig.read_text('ascii'),file)
    ok(net is not None and not path.exists()and not sig.exists(),'missing or partial archive')
    url=ROOT_URL+ticker+'/5m/'+file
    def fetch(u,maxlen):
        time.sleep(.85)
        with net.stream('GET',u)as r:
            r.raise_for_status()
            b=bytearray()
            for chunk in r.iter_bytes(16384):
                b.extend(chunk)
                ok(len(b)<=maxlen,'size')
            return bytes(b)
    signature=fetch(url+'.CHECKSUM',215).decode('ascii')
    data=fetch(url,2_000_000)
    bars=validated(data,signature,file)
    with path.open('xb')as f:f.write(data)
    with sig.open('x',encoding='ascii',newline='\n')as f:f.write(signature)
    return bars
def months(begin,end):
    first=month(begin);last=month(end)
    while first<=last:
        yield first.isoformat()[:7]
        first=plus(first)
def batch(symbol,start,end):
    FOLDER.mkdir(exist_ok=True)
    with httpx.Client(timeout=14,trust_env=False,follow_redirects=False)as c:
        for s in months(start,end):
            try:
                d=spool(symbol,s,c)
                print(symbol,s,len(d),'bars verified',flush=True)
            except httpx.HTTPStatusError as e:
                print('provider',e.response.status_code,s,flush=True)
                raise SystemExit(2)
            except httpx.HTTPError as e:
                print('service error',type(e).__name__,s,flush=True)
                raise SystemExit(3)
if __name__=='__main__':batch(*sys.argv[1:])
