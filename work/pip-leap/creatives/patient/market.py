"""Exact UTC alignment of the authorized SOL and BTC monthly data, no live prices."""
from calendar import monthrange
from collections import Counter,namedtuple
from datetime import datetime,timezone
from pathlib import Path
from zipfile import ZipFile
from io import TextIOWrapper,BytesIO
from decimal import Decimal
from hashlib import sha256
from itertools import chain
import csv,json

BASE=Path(__file__).resolve().parent
WORK=BASE.parents[2]
DIRS={'SOL5':WORK/'pip-eight-evidence'/'candles'/'history',
      'SOL60':BASE.parents[1]/'architecture'/'archive',
      'BTC60':WORK/'pip-eight-evidence'/'macro-archive'}
PRICE=10**8
Bar=namedtuple('Bar','o l c')

def month(y,m):return y*12+m-1
def epoch(m):return int(datetime(m//12,1+m%12,1,tzinfo=timezone.utc).timestamp())//3600
def stamp(i):return datetime.fromtimestamp(i*3600,tz=timezone.utc).strftime('%Y-%m-%d %H:%M')
FIRST=month(2020,12)
SPLICE=month(2024,7)
START=month(2022,1)
END=month(2026,12)

def price(x):
    # Binance kline prices have at most eight significant fractional places.
    a,dot,b=x.partition('.')
    if not a.isdigit() or (dot and not b.isdigit()) or b[8:].strip('0'):raise ValueError('invalid price')
    return int(a)*PRICE+int((b[:8]+'00000000')[:8])

def read_grid(rows,m,unit):
    """Input ordered rows. A single bad subbar rejects the entire hour, without filling gaps."""
    scale=10**3 if m<month(2025,1) else 10**6
    n=epoch(m+1)-epoch(m)
    start=epoch(m)*3600*scale
    step=3600*scale//unit
    groups=[{} for _ in range(n)]
    faults=[set() for _ in range(n)]
    stats=Counter()
    last=-1
    for row in rows:
        stats['rows']+=1
        if len(row)!=12:raise ValueError('unknown row layout')
        raw=int(row[0])
        if not start<=raw<start+n*unit*step:raise ValueError('timestamp beyond month or wrong resolution')
        pos,offset=divmod(raw-start,step)
        h,k=divmod(pos,unit)
        if raw<=last:
            faults[h].add('duplicate' if raw==last else 'unordered')
            faults[(last-start)//(unit*step)].add('unordered_or_duplicate')
        last=raw
        if offset!=0 or int(row[6])!=raw+step-1:
            faults[h].add('irregular')
            continue
        if k in groups[h]:
            faults[h].add('duplicate')
            continue
        o,hi,lo,c=map(price,row[1:5])
        v,q=Decimal(row[5]),Decimal(row[7])
        trades=int(row[8])
        if not 0<lo<=min(o,c)<=max(o,c)<=hi or not all(x.is_finite() for x in (v,q)) or min(v,q,trades)<0:
            faults[h].add('invalid')
        if trades==0 or v==0 or q==0:faults[h].add('inactive')
        groups[h][k]=Bar(o,lo,c)
    valid={}
    rejected={}
    for h in range(n):
        ts=epoch(m)+h
        g=groups[h]
        if len(g)!=unit:
            faults[h].add('missing_slots')
            stats['missing_slots']+=unit-len(g)
        if faults[h]:
            rejected[ts]=sorted(faults[h])
            stats['bad_hours']+=1
            for r in faults[h]:stats['hours_'+r]+=1
        else:
            valid[ts]=Bar(g[0].o,min(b.l for b in g.values()),g[unit-1].c)
            stats['good_hours']+=1
    assert len(valid)+len(rejected)==n
    return valid,rejected,stats

def archive(asset,m):
    use_five=(asset=='SOL' and m<SPLICE)
    unit=12 if use_five else 1
    code=asset+('5' if use_five else '60')
    stem=f"{asset}USDT-{'5m' if use_five else '1h'}-{m//12}-{m%12+1:02}"
    p=DIRS[code]/(stem+'.zip')
    checksum=DIRS[code]/(stem+'.zip.CHECKSUM')
    if p.resolve()!=p or checksum.resolve()!=checksum:raise ValueError('unexpected file link')
    if not p.is_file() or not checksum.is_file():
        reason='missing_archive' if not p.is_file() else 'missing_digest'
        n=epoch(m+1)-epoch(m)
        return {},{t:[reason] for t in range(epoch(m),epoch(m+1))},dict(name=stem,error=reason,bad_hours=n)
    parts=checksum.read_text(encoding='ascii').strip().split()
    data=p.read_bytes()
    digest=sha256(data).hexdigest()
    if len(parts)!=2 or parts[0].lower()!=digest or parts[1].lstrip('*')!=p.name:raise ValueError('checksum '+stem)
    with ZipFile(BytesIO(data)) as f:
        if f.namelist()!=[stem+'.csv']:raise ValueError('unexpected member '+stem)
        with f.open(stem+'.csv') as fp:
            v,r,c=read_grid(csv.reader(TextIOWrapper(fp,encoding='ascii')),m,unit)
    return v,r,dict(name=stem,sha256=digest,**c)

def history():
    tape={}
    report={}
    for asset in ['SOL','BTC']:
        times={}
        gaps={}
        log=[]
        for m in range(FIRST,END):
            bars,rejected,entry=archive(asset,m)
            assert not (times.keys()&bars.keys())
            times.update(bars)
            gaps.update(rejected)
            log.append(entry)
        total=epoch(END)-epoch(FIRST)
        assert len(times)+len(gaps)==total
        tape[asset]=times
        report[asset]=dict(accepted=len(times),expected=total,files=log,
            gaps={stamp(t):v for t,v in gaps.items()})
    return tape,report

def write(name,obj):
    dest=BASE/name
    if dest.resolve()!=dest or dest.parent!=BASE:raise ValueError('outside output directory')
    if name.endswith('.csv'):
        from io import StringIO
        s=StringIO()
        w=csv.DictWriter(s,fieldnames=list(obj[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(obj)
        raw=s.getvalue().encode('utf8')
    else:raw=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf8')
    if dest.exists():assert dest.read_bytes()==raw,'output preserved '+name
    else:
        with dest.open('xb') as f:f.write(raw)
    return sha256(raw).hexdigest()
