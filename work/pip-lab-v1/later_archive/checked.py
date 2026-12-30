"""One-shot acquisition of eight missing Binance public spot archives after both methods are fixed."""
import csv, calendar, hashlib, http.client, io, json, re, sys, time, zipfile
from pathlib import Path
from decimal import Decimal
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
HOST='data.binance.vision'
ARCHIVE='/data/spot/monthly/klines/'
SYMS=('BTCUSDT','SOLUSDT','BNBUSDT','ETHUSDT','XRPUSDT','TAOUSDT','ZECUSDT')
MONTHS=['2026-%02d'%m for m in range(8,12)]
def sha(b):
    return hashlib.sha256(b).hexdigest()
def require(ok,reason):
    if not ok:raise ValueError(reason)
def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')
def put(n,b):
    p=HERE/n
    require(p.resolve()==p and p.parent==HERE and not p.is_symlink(),'destination')
    if not p.exists():
        with p.open('xb') as f:f.write(b)
    require(p.read_bytes()==b,'bytes')
    return sha(b)
def raw(p,bound):
    require(p.resolve()==p and p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=bound,'file')
    return p.read_bytes()
def write(f,v):
    return put(f,(json.dumps(v,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
def label(s,m):
    require(s in SYMS and m in MONTHS,'name')
    return s+'-1h-'+m+'.zip'
def local(s):
    if s=='SOLUSDT':return LAB.parent/'pip-leap/architecture/archive'
    if s=='BTCUSDT':return LAB.parent/'pip-eight-evidence/macro-archive'
    if s in SYMS[2:5]:return LAB/'sectors/archive'

def rows(s,m,b,h):
    key=label(s,m)
    require(0<len(b)<=250000 and 0<len(h)<=256 and h.decode('ascii').split()==[sha(b),key],'checksum')
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        require(z.namelist()==[key[:-4]+'.csv'],'member')
        f=z.infolist()[0]
        require(0<f.file_size<=350000 and not f.flag_bits&1 and f.compress_type in (0,8),'size')
        body=z.read(f).decode('ascii')
    y,num=map(int,m.split('-'))
    start=calendar.timegm((y,num,1,0,0,0))
    hours=24*calendar.monthrange(y,num)[1]
    seen=set()
    last=-1
    inactive=0
    for row in csv.reader(io.StringIO(body),strict=True):
        require(len(row)==12 and all(re.fullmatch(r'[0-9]{1,25}(?:\.[0-9]{1,14})?',v) for v in row),'format')
        t,micro=divmod(int(row[0]),1000000)
        require(micro==0 and t%3600==0 and last<t and start<=t<start+hours*3600 and int(row[6])==(t+3600)*1000000-1,'time')
        op,hi,lo,cl,vol,qv,bv,bq=(Decimal(row[i]) for i in (1,2,3,4,5,7,9,10))
        number=int(row[8])
        require(0<lo<=min(op,cl)<=max(op,cl)<=hi and 0<=bv<=vol and 0<=bq<=qv,'market')
        if min(number,vol,qv)<=0:
            inactive+=1
        else:
            require(Decimal('0.999')*lo*vol<=qv<=Decimal('1.001')*hi*vol,'volume')
        # A display-precision tolerance on each amount complements strict totals.
        dust=Decimal('0.00000001')
        for base,quote in ((bv,bq),(vol-bv,qv-bq)):
            require(Decimal('0.999')*lo*max(0,base-dust)<=quote+dust and
                    max(0,quote-dust)<=Decimal('1.001')*hi*(base+dust),'volume')
        last=t
        seen.add(t)
    return dict(symbol=s,month=m,file=key,sha256=sha(b),checksum_sha256=sha(h),hours=hours,
                bars=len(seen)-inactive,inactive=inactive,missing=hours-len(seen),
                origin=local(s).relative_to(LAB.parent).as_posix() if local(s) else HOST,
                archive='https://'+HOST+ARCHIVE+s+'/1h/'+key)

class Reader:
    def __init__(self):
        self.next=0
        self.calls=0
    def pull(self,s,m,sidecar):
        require(s in ('TAOUSDT','ZECUSDT') and m in MONTHS and self.calls<16,'scope')
        suffix='.CHECKSUM' if sidecar else ''
        bound=256 if sidecar else 250000
        path=ARCHIVE+s+'/1h/'+label(s,m)+suffix
        if self.next>time.monotonic():time.sleep(max(0,self.next-time.monotonic()))
        self.next=time.monotonic()+1.2
        self.calls+=1
        con=http.client.HTTPSConnection(HOST,timeout=17)
        try:
            con.request('GET',path,headers={'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity','Connection':'close'})
            r=con.getresponse()
            require(r.status==200,'HTTP '+str(r.status))
            body=r.read(bound+1)
            require(0<len(body)<=bound,'response size')
            return body
        finally:
            con.close()

def seals(token):
    b=raw(HERE/'Freeze.json',100000)
    require(sha(b)==token,'freeze token')
    x=json.loads(b)
    for k,h in x['study_files'].items():
        p=LAB/k
        require(p.resolve().is_relative_to(LAB) and sha(raw(p,2000000))==h,'changed method')
    require(x['loader']==sha(raw(Path(__file__).resolve(),64000)) and x['plan']==sha(raw(HERE/'Plan.md',64000)),'authoring')
    return token

def collect(token):
    seals(token)
    require(not any((HERE/p).exists()for p in ('Started.json','Manifest.json')),'already started')
    record=dict(freeze=token,start=now())
    write('Started.json',record)
    client=Reader()
    sources=[]
    problem=None
    current=''
    try:
        for s in SYMS:
            folder=local(s)
            for m in MONTHS:
                current=label(s,m)
                side=current+'.CHECKSUM'
                if folder:
                    b,h=raw(folder/current,250000),raw(folder/side,256)
                else:
                    h=client.pull(s,m,True)
                    a=h.decode('ascii').split()
                    require(len(a)==2 and re.fullmatch('[0-9a-f]{64}',a[0]) and a[1]==current,'sidecar')
                    b=client.pull(s,m,False)
                z=rows(s,m,b,h)
                put(current,b);put(side,h)
                sources.append(z)
                require(z['hours']==z['bars'],'incomplete hours')
            print('verified',s,len(sources),'files',client.calls,'requests',flush=True)
    except Exception as exc:
        detail=str(exc) if isinstance(exc,ValueError) and re.fullmatch(r'(?:HTTP [0-9]{3}|checksum|member|market|size|sidecar|file|bytes|volume|format|name|time|incomplete hours|response size)',str(exc)) else 'input unavailable'
        problem=dict(file=current,reason=type(exc).__name__,detail=detail)
    record.update(complete=problem is None and len(sources)==28,end=now(),error=problem,requests=client.calls,
                  hours=sum(v['bars']for v in sources),sources=sources)
    digest=write('Manifest.json',record)
    print('manifest',digest,record['complete'],record['hours'],problem)
    if problem:sys.exit(2)

def reread(h):
    b=raw(HERE/'Manifest.json',100000)
    require(sha(b)==h,'receipt')
    v=json.loads(b)
    seals(v['freeze'])
    require(v['complete'] and v['requests']==16 and v['error'] is None,'not complete')
    inputs=[]
    for s in SYMS:
        for m in MONTHS:
            k=label(s,m)
            inputs.append(rows(s,m,raw(HERE/k,250000),raw(HERE/(k+'.CHECKSUM'),256)))
    require(inputs==v['sources'] and v['hours']==sum(r['bars']for r in inputs)==20496,'history')
    print('verified',len(inputs),'pairs',v['hours'],'hours',h)
if __name__=='__main__':
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12),'runtime')
    require(len(sys.argv)==3 and re.fullmatch('[a-f0-9]{64}',sys.argv[2]),'digest')
    {'take':collect,'verify':reread}[sys.argv[1]](sys.argv[2])
