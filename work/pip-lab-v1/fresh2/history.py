"""Fixed research scope, independent archive checks and an in-memory view. No live order code."""
from pathlib import Path
import csv,calendar,io,zipfile,struct,os,sys,re,datetime,math,collections,json,hashlib,time
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
sys.path.insert(0,str(LAB/'engine'))
import sim as m,rules,race
from tape import canon,sha,get,write,ts,iso,ok
ROSTER=tuple(sorted(p+'USDT'for p in ['BTC','XRP','ETH','BCH','ADA','XEM','LTC']))
H=3600
DAY=24*H
START=ts('2018-01')
FIRST=ts('2018-02')
BREAK=ts('2019-01')
END=ts('2020-01')
MONTHS=tuple(f'{yr}-{mo:02d}'for yr in (2018,2019)for mo in range(1,13))
N=(END-START)//3600
SCHEDULE=list(range((FIRST-START)//H,N,6))
LABELS=tuple(m.LABELS)+('Trend with a cash option','First pullback','Confirmed demand')
HOLDS=tuple(m.HOLD)+(96,24,24)
CASES=m.CASES+(('zero',0,0),)
SENT=LAB/'teams/mood/alternative-me-fng.json'
BASE=ROOT/'archive'
LOCK=ROOT/'Protocol.json'
PIN1='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
FILES=('Read-note.md','Study.md','history.py','receive.py','compare.py','test_fresh.py','compare_all.py')
ST=struct.Struct('<7d')
def design():
    race.proof(PIN1)
    return dict(roster=list(ROSTER),dates=list(MONTHS),arms=list(LABELS),holds=list(HOLDS),seed=m.START,
                cases=[list(z)for z in CASES],previous=PIN1,index_source=sha(get(SENT)),
                files={f:sha(get(ROOT/f))for f in FILES})
def locked(pin):
    body=get(LOCK)
    ok(sha(body)==pin and json.loads(body)['design']==design(),'definition changed')
def freeze():
    ok(not LOCK.exists()and not BASE.exists())
    print(write(LOCK,canon(dict(utc_ns=time.time_ns(),design=design()))))
def basename(sym,ym):
    ok(sym in ROSTER and ym in MONTHS)
    return sym+'-1h-'+ym+'.zip'
def narrow(value):
    ok(type(value)is str and len(value)<=45 and re.fullmatch(r'(?:[0-9]{1,20})(?:\.[0-9]{1,24})?',value),'invalid decimal')
    return D(value)
def usable(o,hi,lo,cl,v,q,take,buyq):
    # The tape is binary. Require a round-trippable decimal for threshold prices.
    if any(D(str(float(z)))!=z for z in (o,hi,lo,cl)):return False
    if (take>0)!=(buyq>0):return False
    if take and not lo*take*D('.999')<=buyq<=hi*take*D('1.001'):return False
    return True
def limits15(hist):
    # Compare the 8% cap to decimal closes, including the endpoint.
    a=D(str(hist[-1][3]));b=D(str(hist[-7][3]))
    last=sum(D(str(row[4]))for row in hist[-6:])
    prior=sum(D(str(row[4]))for row in hist[-30:-6])
    buys=sum(D(str(row[6]))for row in hist[-6:])
    return b<a<=D('1.08')*b and 8*last>=3*prior and 100*buys>55*last
def parsed(sym,ym,blob,checksum):
    expected=basename(sym,ym)
    ok(50<=len(blob)<=250000 and 70<=len(checksum)<=256,'archive limits')
    h,fn=checksum.decode('ascii').strip().split()
    ok(fn==expected and sha(blob)==h,'archive does not match public checksum')
    year,num=map(int,ym.split('-'))
    t=ts(ym)
    n=24*calendar.monthrange(year,num)[1]
    drops=collections.Counter()
    with zipfile.ZipFile(io.BytesIO(blob))as z:
        parts=z.infolist()
        ok(len(parts)==1 and parts[0].filename==fn[:-4]+'.csv','member')
        info=parts[0]
        ok(not info.flag_bits&1 and 0<info.file_size<=350000,'unsafe archive')
        rows=list(csv.reader(io.StringIO(z.read(info).decode('ascii'))))
    ok(0<len(rows)<=n,'row count')
    out={}
    previous=-1
    previous_close=-1
    for idx,fields in enumerate(rows):
        ok(len(fields)==12,'columns')
        for k in (0,6,8):ok(re.fullmatch('[0-9]{1,18}',fields[k]),'integer required')
        stamp,end,ntrade=map(int,(fields[0],fields[6],fields[8]))
        ok(stamp>previous and t*1000<=stamp<(t+n*H)*1000,'time or order')
        previous=stamp
        ok(stamp<=end<stamp+H*1000,'close boundary')
        overlap=previous_close>=stamp or (idx+1<len(rows) and end>=int(rows[idx+1][0]))
        previous_close=max(previous_close,end)
        if overlap:
            drops['overlap']+=1;continue
        if stamp%(H*1000):
            drops['unaligned']+=1;continue
        if end!=stamp+H*1000-1:
            drops['partial']+=1;continue
        op,hi,lo,cl,vol,usd,take,takeusd=(narrow(fields[j])for j in [1,2,3,4,5,7,9,10])
        ok(0<lo<=min(op,cl)<=max(op,cl)<=hi and take<=vol and takeusd<=usd,'price or volume')
        if not ntrade or not vol or not usd:
            drops['inactive']+=1;continue
        if not usable(op,hi,lo,cl,vol,usd,take,takeusd):
            drops['inconsistent']+=1;continue
        ok(lo*vol*D('0.999')<=usd<=hi*vol*D('1.001'),'unit inconsistency')
        j=(stamp//1000-START)//H
        out[j]=(float(op),float(hi),float(lo),float(cl),float(usd),float(ntrade),float(takeusd))
    return out,dict(sha256=h,hours=n,supplied=len(rows),kept=len(out),missing=n-len(out),unaligned=drops['unaligned'],overlap=drops['overlap'],
                    inactive=drops['inactive'],partial=drops['partial'],inconsistent=drops['inconsistent'])
def index():
    rows=json.loads(get(SENT))['data']
    values={}
    for q in rows:
        day=int(q['timestamp'])//DAY
        if not START//DAY<=day<END//DAY:continue
        v=int(q['value'])
        ok(0<=v<=100)
        if day in values:values[day]=None
        else:values[day]=v
    return values
def source(rec):
    name=basename(rec['symbol'],rec['month'])
    if rec['status']=='unavailable':
        ok(rec['http']==404)
        return {}
    ok(rec['status']=='verified')
    rows,meta=parsed(rec['symbol'],rec['month'],get(BASE/name,250000),get(BASE/(name+'.CHECKSUM'),256))
    ok(meta==rec['meta'])
    return rows
def assemble(pin,digest):
    locked(pin)
    mfile=get(ROOT/'Archives.json')
    ok(sha(mfile)==digest)
    doc=json.loads(mfile)
    ok(doc['pin']==pin)
    entries=doc['files']
    ok([(v['month'],v['symbol'])for v in entries]==[(k,s)for k in MONTHS for s in ROSTER])
    tapes=[{}for s in ROSTER]
    for entry in entries:
        rows=source(entry)
        dest=tapes[ROSTER.index(entry['symbol'])]
        ok(not dest.keys()&rows.keys())
        dest.update(rows)
    path=ROOT/'hours.bin'
    raw=bytearray(N*ST.size*len(ROSTER))
    for j,asset in enumerate(tapes):
        for i,bar in asset.items():ST.pack_into(raw,(N*j+i)*ST.size,*bar)
    h=write(path,raw)
    decisions=[]
    mood=index()
    cov={k:[0,0]for k in MONTHS[1:]}
    names=collections.Counter()
    for i in SCHEDULE:
        until=START+i*H
        ym=iso(until)[:7]
        features=[]; demand=[]
        for sym,asset in zip(ROSTER,tapes):
            block=[asset.get(t)for t in range(i-168,i)]
            f=None if any(v is None for v in block)else rules.row(block)
            if f is not None:names[sym]+=1
            features.append(f)
            demand.append(limits15(block)if f is not None else False)
        cov[ym][0]+=sum(x is not None for x in features)>=4
        cov[ym][1]+=1
        decisions.append(canon([i,mood.get(until//DAY-1),features,demand]))
    obs=sum(v[0]for v in cov.values())
    goods=sum(10*v[0]>=7*v[1]for v in cov.values())
    features=write(ROOT/'available.jsonl',b''.join(decisions))
    receipt=dict(pin=pin,archive=digest,binary=h,features=features,rows={sym:len(x)for sym,x in zip(ROSTER,tapes)},
               dates=len(SCHEDULE),full=obs,eligible=goods,months=cov,complete_history=dict(names),
               coverage_pass=(10*obs>=7*len(SCHEDULE)and goods>=18),index_days=sum(v is not None for v in mood.values()))
    sig=write(ROOT/'Prepared.json',canon(receipt))
    print(sig,receipt['dates'],obs,goods,receipt['coverage_pass'],receipt['rows'])
class Tape:
    syms=ROSTER
    n=N
    start=START
    def __init__(self,proof):
        self.body=get(ROOT/'hours.bin')
        ok(sha(self.body)==proof['binary'] and len(self.body)==N*len(ROSTER)*ST.size)
    def col(self,j,i,k):
        ok(0<=j<len(ROSTER)and 0<=i<N and 0<=k<7)
        return ST.unpack_from(self.body,(N*j+i)*ST.size)[k]
if __name__=='__main__':
    args=sys.argv[1:]
    if args==['freeze']:freeze()
    elif len(args)==3 and args[0]=='assemble':assemble(*args[1:])
    else:raise ValueError('freeze or assemble')
