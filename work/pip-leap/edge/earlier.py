"""Source adapter for the earlier comparison. Running without flags tests memory fixtures only."""
from io import BytesIO,TextIOWrapper
from zipfile import ZipFile,ZIP_DEFLATED
from datetime import datetime,timezone
from calendar import monthrange
from pathlib import Path
from decimal import Decimal
from hashlib import sha256
import csv,json,sys
from oracle import ASSETS,HOURS,evaluate,interval,synthetic

HERE=Path(__file__).resolve().parent
FIRST=31*24
END=FIRST+730*24

def parse(raw,stem,base,expected):
    """Confirm archive identity, bounds and continuous completed bars."""
    out=[]
    with ZipFile(BytesIO(raw)) as z:
        assert z.namelist()==[stem+'.csv'],(stem,'member mismatch')
        with z.open(stem+'.csv') as f:
            for k,row in enumerate(csv.reader(TextIOWrapper(f,encoding='utf-8-sig'))):
                assert len(row)==12,(stem,k,'unexpected field count')
                at=base+k*3600
                scale=1_000_000 if int(row[0])>100_000_000_000_000 else 1000
                assert int(row[0])==at*scale and int(row[6])==(at+3600)*scale-1,(stem,k,'time mismatch')
                p=tuple(Decimal(x)*100000000 for x in row[1:5])
                assert all(x.is_finite() and x==int(x) for x in p)
                o,h,l,c=map(int,p)
                assert 0<l<=min(o,c)<=max(o,c)<=h,(stem,k,'invalid bounds')
                assert Decimal(row[5])>0 and Decimal(row[7])>0 and int(row[8])>0,(stem,k,'inactive bar')
                out.append((o,l,c))
    assert len(out)==expected,(stem,len(out),expected)
    return out

def source(sidecars):
    allbars={}
    manifest={}
    for asset in ASSETS:
        folder=(HERE.parents[1]/'pip-eight-evidence'/'macro-archive' if asset=='BTC'
                else HERE.parent/'architecture'/'archive')
        bars=[]
        for j in range(25):
            year=2024+(j+6)//12
            month=(j+6)%12+1
            stem=f'{asset}USDT-1h-{year}-{month:02d}'
            path=folder/(stem+'.zip')
            raw=path.read_bytes()
            digest=sha256(raw).hexdigest()
            if sidecars:
                expected=path.with_suffix('.zip.CHECKSUM').read_text(encoding='ascii').strip().split()
                assert expected[0].lower()==digest and expected[1].lstrip('*')==path.name,(path,'checksum')
            base=int(datetime(year,month,1,tzinfo=timezone.utc).timestamp())
            count=24*monthrange(year,month)[1]
            bars.extend(parse(raw,stem,base,count))
            manifest[stem]=digest
        assert len(bars)==END
        allbars[asset]=bars
    return allbars,manifest

def scenarios(bars):
    results={}
    fills={}
    for rule in HOURS:
        rs={}
        for fee,delay,mode in [(20,1,'switch'),(0,1,'switch'),(10,1,'switch'),(50,1,'switch'),
                              (20,0,'switch'),('stress',1,'switch'),(20,1,'timer'),(20,1,'wait')]:
            row=evaluate(rule,bars,FIRST,fee,delay,mode)
            key=f'{fee}-{delay}-{mode}'
            assert len(row['daily'])==730 and sum(row['daily'])==row['net']
            if key=='20-1-switch':
                row['interval']=interval(row['daily'],rule)
                fills[rule]=row['fills']
            del row['daily'],row['fills']
            rs[key]=row
        results[rule]=rs
    return results,fills

def fixtures():
    synthetic()
    fake='DUMMYUSDT-1h-2025-02'
    start=1738368000
    for scale in [1000,1000000]:
        t=start*scale
        text=f'{t},99.0,105,98.0,101,11,{t+3600*scale-1},1200,42,1,99,0\n'
        z=BytesIO()
        with ZipFile(z,'w',ZIP_DEFLATED) as f:f.writestr(fake+'.csv',text)
        raw=z.getvalue()
        assert parse(raw,fake,start,1)==[(9900000000,9800000000,10100000000)]
        for name,base,count in [(fake,start,2),(fake,start+1,1),(fake+'X',start,1)]:
            try:parse(raw,name,base,count)
            except AssertionError:continue
            raise AssertionError('accepted inconsistent data')
    assert interval([1]*730,'LAGGARD')==([730,730],[730.,730.])
    print('PASS memory ZIP, milliseconds, microseconds, length, identity, timestamp and bootstrap checks.')

if __name__=='__main__':
    if '--archive' not in sys.argv:
        fixtures()
    else:
        bars,hashes=source('--sidecars' in sys.argv)
        result,paths=scenarios(bars)
        if '--save' in sys.argv:
            with (HERE/'earlier-ledger.json').open('x',encoding='utf8') as f:
                json.dump(dict(result=result,ledger=paths,sha256=hashes,verified_sidecars='--sidecars' in sys.argv),f)
        print(json.dumps(result))
