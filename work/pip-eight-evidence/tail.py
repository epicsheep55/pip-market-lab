"""Public daily five-minute SOLUSDC prices, complete Dec 1-24 only."""
import datetime as dt
from spot import ROOT,FOLDER,sha,slot,ok
import zipfile,csv,io,math,time,httpx
def validate(d,data,digest):
    file='SOLUSDC-5m-'+d.isoformat()+'.zip'
    ok(digest.split()==[sha(data),file] and len(data)<150000,'daily checksum')
    with zipfile.ZipFile(io.BytesIO(data))as z:
        ok(len(z.filelist)==1 and z.filelist[0].filename==file[:-4]+'.csv'
            and z.filelist[0].file_size<=190000,'unexpected archive')
        lines=z.read(z.filelist[0]).decode('ascii').splitlines()
    ok(len(lines)==288 and slot(d)+86400<time.time(),'incomplete daily file')
    bars={}
    for j,row in enumerate(csv.reader(lines)):
        t=slot(d)+j*300
        ok(len(row)==12 and int(row[0])==t*10**6 and int(row[6])+1==(t+300)*10**6,'time')
        a,h,l,c,v,usd=map(float,row[1:6]+[row[7]])
        ok(all(map(math.isfinite,(a,h,l,c,v,usd)))and 0<l<=min(a,c)<=max(a,c)<=h and min(v,usd)>0 and int(row[8])>0,'daily bar')
        bars[t]=(a,h,l,c,usd)
    return bars
def load_tail(client=None):
    q={}
    for i in range(1,25):
        d=dt.date(2026,12,i);file='SOLUSDC-5m-'+d.isoformat()+'.zip'
        out=FOLDER/file;sig=FOLDER/(file+'.CHECKSUM')
        ok(out.resolve()==out and sig.resolve()==sig,'path')
        if out.exists() and sig.exists():
            bars=validate(d,out.read_bytes(),sig.read_text('ascii'))
        else:
            ok(not out.exists() and not sig.exists() and client is not None,'cache incomplete')
            url='https://data.binance.vision/data/spot/daily/klines/SOLUSDC/5m/'+file
            def get(u,cap):
                time.sleep(.75)
                with client.stream('GET',u)as r:
                    r.raise_for_status()
                    bin=bytearray()
                    for chunk in r.iter_bytes(8192):
                        bin.extend(chunk);ok(len(bin)<cap,'large response')
                    return bytes(bin)
            digest=get(url+'.CHECKSUM',200).decode('ascii')
            data=get(url,150000)
            bars=validate(d,data,digest)
            with out.open('xb')as f:f.write(data)
            with sig.open('x',encoding='ascii',newline='\n')as f:f.write(digest)
        print(d,len(bars),'bars',flush=True)if client is not None else None
        q.update(bars)
    return q
if __name__=='__main__':
    from native import confirm
    confirm()
    with httpx.Client(timeout=14,trust_env=False,follow_redirects=False) as c: print('verified',len(load_tail(c)))
