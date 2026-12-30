"""Checksum-bound public hourly prices. No credentials, orders or network imports."""
import calendar,csv,gzip,hashlib,io,json,math,mmap,os,re,struct,time,zipfile,sys
from datetime import datetime as dt,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'inputs'
ARCH=ROOT.parent/'pip-leap'/'architecture'
PLAN=ROOT/'protocol.json'
MANIFEST='761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078'
ST=struct.Struct('<7d')
SYMS=('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')
ECO=('BONKUSDC','JUPUSDC','ORCAUSDC','PYTHUSDC','RAYUSDC','SOLUSDC','WIFUSDC')
UTC=timezone.utc
def ok(x,msg='unexpected input'):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def get(p,limit=20_000_000):
    ok(p==p.resolve()and p.is_file()and 0<p.stat().st_size<=limit,'file '+p.name)
    return p.read_bytes()
def canon(x):return (json.dumps(x,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))+'\n').encode()
def write(p,b):
    ok(p==p.resolve()and not p.is_symlink()and p.is_relative_to(ROOT),'unsafe destination')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    ok(get(p,100000000)==b,'changed '+p.name)
    return sha(b)
def ts(ym):return int(dt.fromisoformat(ym+'-01').replace(tzinfo=UTC).timestamp())
def iso(t):return dt.fromtimestamp(t,UTC).strftime('%Y-%m-%d %H:%M')
def month(x):
    name=x['file'];sym=x['symbol'];ym=x['month']
    ok(name==sym+'-1h-'+ym+'.zip'and sym in SYMS)
    loc=ARCH/'archive'if sym!='BTCUSDT'else ROOT.parent/'pip-eight-evidence'/'macro-archive'
    raw=get(loc/name,250000)
    ok(get(loc/(name+'.CHECKSUM'),220).decode('ascii').split()==[sha(raw),name]and sha(raw)==x['sha256'],'source hash')
    with zipfile.ZipFile(io.BytesIO(raw))as z:
        ok(z.namelist()==[name[:-4]+'.csv']and z.infolist()[0].file_size<=350000)
        rows=list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('ascii'))))
    y,m=map(int,ym.split('-'))
    ok(len(rows)==x['hours']==x['bars']==24*calendar.monthrange(y,m)[1] and not x['inactive'])
    unit=1_000_000 if y>=2025 else 1000
    start=ts(ym)
    for i,r in enumerate(rows):
        t=start+3600*i
        ok(len(r)==12 and int(r[0])==t*unit and int(r[6])==(t+3600)*unit-1)
        o,h,l,c,v,q,basebuy,buy=(float(r[j])for j in (1,2,3,4,5,7,9,10));n=int(r[8])
        ok(0<l<=min(o,c)<=max(o,c)<=h and min(v,q,n)>0 and 0<=basebuy<=v and 0<=buy<=q and .999*l*v<=q<=1.001*h*v)
        ok(all(math.isfinite(a)for a in (o,h,l,c,v,q,buy)))
        yield ST.pack(o,h,l,c,q,n,buy)
def majors():
    doc=get(ARCH/'manifest.json')
    ok(sha(doc)==MANIFEST)
    index=json.loads(doc)['sources']
    months=[f'{y}-{m:02}' for y in (2024,2025,2026)for m in range(1,13)if (2024,7)<=(y,m)<=(2026,7)]
    rec={(x['symbol'],x['month']):x for x in index}
    ok(len(rec)==len(index)==175)
    for sym in SYMS:
        buf=bytearray()
        for m in months:
            for bar in month(rec[sym,m]):buf+=bar
        yield sym,buf
def build(group,start,end,rows,sources):
    n=(ts(end)-ts(start))//3600
    info=dict(source=sources,start=ts(start),end=ts(end),hours=n,group=group,symbols=[],bar='open high low close quote count takerQuote')
    store=bytearray()
    for s,raw in rows:
        ok(len(raw)==n*ST.size and s not in info['symbols'])
        info['symbols'].append(s);store+=raw
    ok(len(info['symbols'])==7)
    DATA.mkdir(exist_ok=True)
    info['sha']=write(DATA/(group+'.bin'),store)
    h=write(DATA/(group+'.json'),canon(info))
    print(group,n,len(store),h)
    return info
class Tape:
    def __init__(self,name,proof):
        ok(name in ('majors','solana'))
        p=DATA/(name+'.json')
        raw=get(p);ok(sha(raw)==proof,'metadata changed')
        info=json.loads(raw);self.start=info['start'];self.end=info['end']
        self.n=info['hours'];self.syms=tuple(info['symbols'])
        ok(self.n*3600==self.end-self.start and self.syms==(SYMS if name=='majors'else ECO))
        f=DATA/(name+'.bin')
        ok(f==f.resolve() and f.stat().st_size==len(self.syms)*self.n*ST.size)
        with f.open('rb')as h:self.data=mmap.mmap(h.fileno(),0,access=mmap.ACCESS_READ)
        ok(sha(self.data)==info['sha'],'data changed')
    def col(self,j,i,k):
        if i<0 or i>=self.n or j<0 or j>=len(self.syms)or k<0 or k>=7:raise IndexError('tape boundary')
        return struct.unpack_from('<d',self.data,(j*self.n+i)*ST.size+8*k)[0]
    def close(self):self.data.close()
if __name__=='__main__':
    ok(sys.argv[1:]==['majors'])
    build('majors','2024-07','2026-08',majors(),MANIFEST)
