"""Extract a fixed public archive table without reading live or prospective files."""
from calendar import monthrange
from collections import defaultdict
from datetime import datetime,timedelta,timezone
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
D=Path(__file__).resolve().parent
DOCUMENT='28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd'
BEGIN=datetime(2025,2,1,tzinfo=timezone.utc)
END=datetime(2026,8,1,tzinfo=timezone.utc)
WEEK=timedelta(days=7)
TIMES=[BEGIN+i*WEEK for i in range(78)]
SETS={'mixed':'BNB BTC ETH TAO XRP ZEC'.split(),'ecosystem':'BONK JUP ORCA PYTH RAY WIF'.split()}
def check():
    assert sha256((D/'Weekly-design.md').read_bytes()).hexdigest()==DOCUMENT
    assert (END-BEGIN).days==546 and TIMES[-1]+WEEK==END and all(d.weekday()==5 for d in TIMES)
    assert all(assets==sorted(set(assets)) and len(assets)==6 for assets in SETS.values())

def location(symbol,interval,month):
    if interval==5:
        root=D.parents[1]/'pip-eight-evidence'/'sibling-archive'
    elif symbol=='BTC':
        root=D.parents[1]/'pip-eight-evidence'/'macro-archive'
    else:
        root=D.parent/'architecture'/'archive'
    label='5m' if interval==5 else '1h'
    return root/f'{symbol}USDT-{label}-{month}.zip'

def schedule(interval):
    requests=defaultdict(dict)
    for i,time in enumerate(TIMES):
        pts=[]
        if i<76:pts.append(('open0',time,1))
        if 0<i<=76:pts.append(('before',time-timedelta(minutes=interval),4))
        if i>=1:pts.append(('open1',time+timedelta(hours=1),1))
        for kind,at,col in pts:
            t=int(at.timestamp())*1000000
            month=at.strftime('%Y-%m')
            assert t not in requests[month]
            requests[month][t]=(i,kind,col)
    assert sum(map(len,requests.values()))==229
    return requests

def scan(symbol,interval,month,wanted):
    file=location(symbol,interval,month)
    expected,name=Path(str(file)+'.CHECKSUM').read_text(encoding='ascii').strip().split()
    blob=file.read_bytes()
    assert name==file.name and sha256(blob).hexdigest()==expected
    start=datetime.strptime(month,'%Y-%m').replace(tzinfo=timezone.utc)
    stamp=int(start.timestamp())*1000000
    stride=interval*60*1000000
    n=monthrange(start.year,start.month)[1]*24*60//interval
    seen=0
    captures={}
    with ZipFile(BytesIO(blob)) as z:
        assert z.namelist()==[file.stem+'.csv']
        with z.open(file.stem+'.csv') as src:
            for i,line in enumerate(src):
                t=int(line.split(b',',1)[0])
                assert t==stamp+i*stride,(file.name,i,t)
                seen+=1
                if t not in wanted:continue
                cells=line.decode('ascii').strip().split(',')
                assert len(cells)==12 and int(cells[6])==t+stride-1
                count=int(cells[8])
                assert count>=0
                idx,kind,col=wanted[t]
                o,h,l,c=map(F,cells[1:5])
                okay=0<l<=min(o,c)<=max(o,c)<=h and count>0
                captures[idx,kind]=cells[col] if okay else None
    assert seen==n and len(captures)==len(wanted)
    return file.name,dict(sha256=expected,rows=n,boundaries=len(captures)),captures

def extract():
    check()
    sources={}
    panels={}
    invalid=[]
    for panel,assets in SETS.items():
        interval=60 if panel=='mixed' else 5
        points={a:[{} for _ in TIMES] for a in assets}
        req=schedule(interval)
        for asset in assets:
            for month,wanted in sorted(req.items()):
                name,proof,rows=scan(asset,interval,month,wanted)
                assert name not in sources
                sources[name]=proof
                for (index,kind),value in rows.items():
                    assert kind not in points[asset][index]
                    points[asset][index][kind]=value
                    if value is None:invalid.append([asset,index,kind])
        panels[panel]=points
    assert len(sources)==216
    return dict(design=DOCUMENT,dates=[t.isoformat() for t in TIMES],raw=panels,sources=sources,invalid=invalid)
if __name__=='__main__':
    report=extract()
    blob=(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n').encode()
    p=D/'weekly-observations.json'
    if p.exists():assert blob==p.read_bytes()
    else:
        with p.open('xb') as f:f.write(blob)
    print(sha256(blob).hexdigest(),len(blob),sum(s['rows']for s in report['sources'].values()),'rows')
    print(report['invalid'][:10],len(report['invalid']))
