"""Public market benchmark archive. No credential, order or account endpoint."""
import io,zipfile,csv,time,math,httpx,sys
from datetime import date
from collections import Counter
import native as n,spot
from native import ok,H,D,ROOT,sha
BASE=ROOT/'macro-archive'
def parse(m,raw,sign):
    fname='BTCUSDT-1h-'+m+'.zip'
    ok(sign.split()==[sha(raw),fname]and len(raw)<180000,'checksum or size')
    with zipfile.ZipFile(io.BytesIO(raw))as z:
        ok(len(z.filelist)==1 and z.filelist[0].filename==fname[:-4]+'.csv' and z.filelist[0].file_size<390000,'member')
        rows=list(csv.reader(z.read(z.filelist[0]).decode('ascii').splitlines()))
    ok(0<len(rows)<=750 and all(len(r)==12 for r in rows),'columns')
    begin=spot.slot(spot.month(m));end=spot.slot(spot.plus(spot.month(m)))
    unit=1_000_000 if m>='2025-01'else 1_000
    ok(end<time.time(),'unfinished')
    keys=Counter(int(r[0])for r in rows)
    a={};bad=[]
    for r in rows:
        x,y=int(r[0]),int(r[6]);t=x//unit
        o,h,l,c,v,d=map(float,r[1:6]+[r[7]])
        if not(keys[x]==1 and x%(unit*H)==0 and begin<=t<end and y==x+H*unit-1
               and all(math.isfinite(k)and k>0 for k in (o,h,l,c,v,d))
               and int(r[8])>0 and l<=min(o,c)<=max(o,c)<=h):
            bad.append(t);continue
        a[t]=c
    return a,dict(month=m,digest=sha(raw),valid=len(a),bad=bad,absent=(end-begin)//H-len(a))
def load(m,client=None):
    ok('2020-12'<=m<='2026-11'and spot.month(m).strftime('%Y-%m')==m,'range')
    filename=f'BTCUSDT-1h-{m}.zip'
    f=BASE/filename;sig=BASE/(filename+'.CHECKSUM')
    ok(f.resolve()==f and sig.resolve()==sig,'location')
    if f.is_file()and sig.is_file():return parse(m,f.read_bytes(),sig.read_text('ascii'))
    ok(client is not None and not f.exists()and not sig.exists(),'unavailable')
    def get(suff,limit):
        time.sleep(1.7)
        with client.stream('GET',spot.ROOT_URL+'BTCUSDT/1h/'+filename+suff)as r:
            r.raise_for_status();buf=bytearray()
            for chunk in r.iter_bytes(8192):
                buf.extend(chunk);ok(len(buf)<=limit,'response')
        return bytes(buf)
    sign=get('.CHECKSUM',196).decode('ascii')
    raw=get('',180000)
    x=parse(m,raw,sign)
    with f.open('xb')as w:w.write(raw)
    with sig.open('x',encoding='ascii',newline='\n')as w:w.write(sign)
    return x
def hashplan():return n.hashes(['External.md','macro_prices.py','macro.py','native.py','historical-index.json','selection.json','Protocol.md'])
def guard():
    plan=n.read('macro-plan.json');ok(hashplan()==plan['files'],'plan change')
def run():
    guard();BASE.mkdir(exist_ok=True)
    hist=[]
    with httpx.Client(timeout=14,trust_env=False,follow_redirects=False)as c:
        for m in spot.months('2020-12','2026-11'):
            try:a,info=load(m,c)
            except httpx.HTTPStatusError as e:
                print('provider',m,e.response.status_code);return 2
            except httpx.HTTPError as e:print('connection',m,type(e).__name__);return 3
            hist.append(info)
            if m[-2:]in ('01','11')or info['bad']:print(m,len(a),info['absent'],flush=True)
    print(n.write('macro-series.json',hist));return 0
if __name__=='__main__':
    if sys.argv[1]=='seal':
        ok(not BASE.exists(),'already started')
        print(n.write('macro-plan.json',dict(at=time.time(),files=hashplan())))
    else:sys.exit(run())

