"""Read only checksum-bound public Binance monthly hourly candles, at most once each."""
from pathlib import Path
import sys
if not (sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__):raise SystemExit('Use Python 3.12 -I -B')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from matrix import *
import httpx
BASE='https://data.binance.vision/data/spot/monthly/klines'
class ProviderStop(Exception):pass
class Reader:
    def __init__(self,client):
        self.c=client
        self.last=None
        self.trail=[]
    def fetch(self,s,ym,proof):
        name=label(s,ym)+('.CHECKSUM'if proof else '')
        limit=256 if proof else 250000
        for i in range(3):
            if self.last is not None:
                wait=1.68-(time.monotonic()-self.last)
                if wait>0:time.sleep(wait)
            at=time.monotonic()
            gap=None if self.last is None else round((at-self.last)*1_000_000)
            ok(gap is None or gap>=1650000,'spacing')
            self.last=at
            row=dict(name=name,attempt=i+1,at=time.time_ns(),gap_us=gap)
            self.trail.append(row)
            try:
                self.c.cookies.clear()
                with self.c.stream('GET',BASE+'/'+s+'/1h/'+name)as res:
                    code=res.status_code
                    row['code']=code
                    if code==404:return None
                    if code!=200 and "retry-after" in res.headers:raise ProviderStop("provider requested delay")
                    if code in (500,502,503,504):raise httpx.ReadError('temporary error')
                    if code!=200:raise ProviderStop('HTTP '+str(code))
                    length=res.headers.get("content-length")
                    if length is not None:ok(re.fullmatch('[0-9]{1,12}',length)and 0<int(length)<=limit,'content length')
                    ok(res.headers.get("content-encoding","identity").lower()=="identity",'encoding')
                    buf=bytearray()
                    for block in res.iter_bytes(16384):
                        buf.extend(block)
                        ok(len(buf)<=limit,'oversized response')
                    ok(buf and (length is None or int(length)==len(buf)),'incomplete body')
                    row.update(sha=sha(buf),length=len(buf))
                    return bytes(buf)
            except httpx.TransportError as exc:
                row['issue']=type(exc).__name__
                if i==2:raise ProviderStop('transport '+type(exc).__name__)from None
                time.sleep(3*2**i)
            finally:row['end']=time.time_ns()
    def get_pair(self,s,m,plan):
        filename=label(s,m);meta=CACHE/(filename+'.json')
        ok(not meta.exists())
        reference=plan['found'].get(filename)
        rec=dict(symbol=s,month=m,folder=reference['folder']if reference else'new')
        if reference:
            folder=OLD[reference['folder']]
            a=read(folder/filename,250000)
            c=read(folder/(filename+'.CHECKSUM'),256)
            ok((sha(a),sha(c))==(reference['sha256'],reference['proof']))
        else:
            c=self.fetch(s,m,True)
            if c is not None:ok(re.fullmatch(rb'[0-9a-f]{64}\s+'+re.escape(filename.encode('ascii'))+rb'\s*',c),'unexpected checksum')
            a=self.fetch(s,m,False) if c is not None else None
            if a is None:rec.update(status='missing',http=404,missing='archive'if c is not None else'checksum')
        if a is not None:
            _,info=decode(s,m,a,c)
            rec.update(status='verified',info=info)
            if not reference:
                once(CACHE/filename,a)
                once(CACHE/(filename+'.CHECKSUM'),c)
        once(meta,canon(rec))
        return rec
def collect(pin):
    plan=locked(pin)
    ok(not CACHE.exists()and not (ROOT/'STOPPED.json').exists()and not (ROOT/'Downloads.json').exists())
    CACHE.mkdir()
    ok(CACHE==CACHE.resolve()and not CACHE.is_symlink())
    t=time.time_ns();data=[]
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=14,headers={
       'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity'})as c:
        r=Reader(c)
        try:
            for m in DATES:
                for s in PAIRS:
                    data.append(r.get_pair(s,m,plan))
                print('month',m,'checked',len(data),'usable files',sum(k['status']=='verified'for k in data),'requests',len(r.trail),flush=True)
        except (ProviderStop,OSError,ValueError,zipfile.BadZipFile)as exc:
            ref=type(exc).__name__
            if isinstance(exc,(ValueError,ProviderStop)):ref+=' '+str(exc)[:135]
            once(ROOT/'STOPPED.json',canon(dict(pin=pin,at=time.time_ns(),reason=ref,trail=r.trail,count=len(data))))
            raise SystemExit(ref)
    ok(len(data)==99)
    print('downloads',once(ROOT/'Downloads.json',canon(dict(pin=pin,start=t,end=time.time_ns(),files=data,count=len(data),trail=r.trail))))
if __name__=='__main__':collect(sys.argv[1])
