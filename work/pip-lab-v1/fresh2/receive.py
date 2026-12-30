"""One finite public data read per file. Treat an unavailable archive as unknown."""
from history import *
import httpx
SITE='https://data.binance.vision/data/spot/monthly/klines'
class Paused(Exception):pass
class Public:
    def __init__(self,client):
        self.client=client
        self.at=0
        self.requests=0
    def read(self,s,ym,ck):
        name=basename(s,ym)+('.CHECKSUM'if ck else '')
        cap=256 if ck else 250000
        for n in range(3):
            time.sleep(max(0,self.at-time.monotonic()))
            self.at=time.monotonic()+1.65
            self.requests+=1
            try:
                with self.client.stream('GET',SITE+'/'+s+'/1h/'+name)as response:
                    code=response.status_code
                    if code==404:return None
                    if 500<=code<600:raise httpx.ReadError('server')
                    if code!=200:raise Paused('request blocked '+str(code))
                    raw=bytearray()
                    for chunk in response.iter_bytes(16384):
                        raw.extend(chunk)
                        ok(len(raw)<=cap,'too large')
                    return bytes(raw)
            except httpx.TransportError as err:
                if n==2:raise Paused('transport stopped '+type(err).__name__)from None
                time.sleep(3*2**n)
    def pair(self,s,ym):
        name=basename(s,ym)
        local=BASE/(name+'.meta')
        if local.exists():
            obj=json.loads(get(local))
            ok((s,ym)==(obj['symbol'],obj['month']))
            source(obj)
            return obj
        details=dict(symbol=s,month=ym,start_ns=time.time_ns())
        ck=self.read(s,ym,True)
        zipdata=self.read(s,ym,False) if ck is not None else None
        if ck is None or zipdata is None:
            details.update(status='unavailable',http=404,file='archive'if ck is not None else 'checksum')
        else:
            ok(ck.decode('ascii').strip().split()==[sha(zipdata),name],'archive identity')
            write(BASE/name,zipdata)
            write(BASE/(name+'.CHECKSUM'),ck)
            bars,meta=parsed(s,ym,zipdata,ck)
            details.update(status='verified',meta=meta)
        details['end_ns']=time.time_ns()
        write(local,canon(details))
        return details
def seed(pin):
    locked(pin)
    old=LAB/'fresh'
    ok(sha(get(old/'Protocol.json'))=='3afac86bd853dfacb8c57ea2af858c57e0dad1b74af53316563daa2380adfe3f')
    ok(not (old/'PAUSED.json').exists())
    metadata=[]
    original=old/'archive'
    for f in sorted(original.glob('*.meta')):
        src=get(f)
        obj=json.loads(src)
        n=basename(obj['symbol'],obj['month'])
        ok(f.name==n+'.meta'and obj['month'] in MONTHS[:2])
        if obj['status']=='verified':
            z=get(original/n)
            c=get(original/(n+'.CHECKSUM'))
            ok(sha(z)==obj['meta']['sha256'])
            _,obj['meta']=parsed(obj['symbol'],obj['month'],z,c)
            write(BASE/n,z)
            write(BASE/(n+'.CHECKSUM'),c)
        else:ok(obj['http']==404 and obj['status']=='unavailable')
        obj['original_meta_hash']=sha(src)
        write(BASE/f.name,canon(obj))
        metadata.append((f.name,sha(src)))
    ok(len(metadata)==9)
    diag=old/'diagnosis'
    n=basename('BTCUSDT','2018-02')
    z=get(diag/n);c=get(diag/(n+'.CHECKSUM'))
    ok(sha(z)=='4e040b57a38af99b1f86efb12d95aed406b575af67b8038831523ff6362225d1')
    _,m=parsed('BTCUSDT','2018-02',z,c)
    write(BASE/n,z);write(BASE/(n+'.CHECKSUM'),c)
    obj=dict(symbol='BTCUSDT',month='2018-02',status='verified',meta=m,source='diagnostic clock check')
    write(BASE/(n+'.meta'),canon(obj))
    write(ROOT/'Reuse.json',canon(dict(pin=pin,previous=metadata,diagnostic=sha(z))))
def fetch(pin):
    locked(pin)
    ok(not (ROOT/'PAUSED.json').exists()and not (ROOT/'Archives.json').exists())
    ok(not BASE.is_symlink()and BASE.resolve()==BASE)
    BASE.mkdir(exist_ok=True)
    seed(pin)
    data=[]
    start=time.time_ns()
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=14,
        headers={'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity'})as c:
        p=Public(c)
        try:
            for month in MONTHS:
                for sym in ROSTER:
                    data.append(p.pair(sym,month))
                if month.endswith(('01','04','07','10','12')):
                    print(month,'considered',len(data),'available',sum(t['status']=='verified'for t in data),'requests',p.requests,flush=True)
        except Paused as e:
            write(ROOT/'PAUSED.json',canon(dict(pin=pin,stamp=time.time_ns(),reason=str(e))))
            raise SystemExit(e)
    digest=write(ROOT/'Archives.json',canon(dict(pin=pin,files=data,requests=p.requests,start=start,end=time.time_ns())))
    print('dataset',digest,'complete')
if __name__=='__main__':
    ok(len(sys.argv)==2)
    fetch(sys.argv[1])
