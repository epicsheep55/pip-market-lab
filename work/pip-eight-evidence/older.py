"""Read-only public monthly market files from a historical SOL spot listing."""
from pathlib import Path
from datetime import date
import time,sys,httpx
import spot,native as n
from native import ok
EARLY=spot.FOLDER/'history'
def one(s,net=None):
    ok(date(2020,10,1)<=spot.month(s)<=date(2024,12,1),'period')
    file='SOLUSDT-5m-'+s+'.zip'
    p=EARLY/file;h=EARLY/(file+'.CHECKSUM')
    ok(p.resolve()==p and h.resolve()==h,'unexpected file path')
    if p.exists()and h.exists():
        return spot.validated(p.read_bytes(),h.read_text('ascii'),file)
    ok(net and not p.exists()and not h.exists(),'missing historical month '+s)
    def get(suffix,limit):
        time.sleep(1.0)
        with net.stream("GET",spot.ROOT_URL+'SOLUSDT/5m/'+file+suffix)as response:
            response.raise_for_status()
            b=bytearray()
            for block in response.iter_bytes(16384):
                b.extend(block);ok(len(b)<limit,'large response')
            return bytes(b)
    sig=get('.CHECKSUM',200).decode('ascii')
    raw=get('',2_000_000)
    packet=spot.validated(raw,sig,file)
    with p.open('xb')as f:f.write(raw)
    with h.open('x',encoding='ascii',newline='\n')as f:f.write(sig)
    return packet
def load():
    v={}
    for m in spot.months('2020-10','2024-12'):
        v.update(one(m))
    return v
if __name__=='__main__':
    EARLY.mkdir(exist_ok=True)
    doc=n.read('weekly-prespec.json')
    ok(doc['files']==n.hashes(doc['files']),'declarations changed')
    with httpx.Client(timeout=20,trust_env=False,follow_redirects=False)as c:
        for m in spot.months('2020-10','2024-12'):
            try:print(m,len(one(m,c)),flush=True)
            except httpx.HTTPStatusError as e:
                print('unavailable',m,e.response.status_code,flush=True)
                raise SystemExit(2)
            except httpx.HTTPError as e:
                print(type(e).__name__);raise SystemExit(3)
