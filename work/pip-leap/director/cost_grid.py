"""Read only the frozen 216 archives, one month at a time. Native price integers have 18 decimals."""
from __future__ import annotations
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile
import json

D = Path(__file__).resolve().parent
DOC = '2aadf6a998ce00ff561ab55900620391a1899075817170d136a10fda98ac7423'
INPUT = '7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423'
NAMES = {'mixed':'BNB BTC ETH TAO XRP ZEC'.split(),'ecosystem':'BONK JUP ORCA PYTH RAY WIF'.split()}
BEGIN = datetime(2025,2,1,tzinfo=timezone.utc)
BLOCK = 720
HOURS = BLOCK * 18
INITIAL = int(BEGIN.timestamp()) * 1_000_000
MONTHS = tuple((2025,m) for m in range(2,13)) + tuple((2026,m) for m in range(1,8))
SCALE = 10**18

def require(cond, reason):
    if not cond:
        raise ValueError(reason)

def check_design():
    require(sha256((D/'Cost-anchor.md').read_bytes()).hexdigest()==DOC,'specification drift')
    require((BEGIN+timedelta(hours=HOURS)).isoformat()=='2026-07-26T00:00:00+00:00','last boundary')
    require((BEGIN+timedelta(hours=HOURS//2)).isoformat()=='2025-10-29T00:00:00+00:00','half boundary')

def proof():
    check_design()
    body=(D/'weekly-observations.json').read_bytes()
    require(sha256(body).hexdigest()==INPUT,'archive reference modified')
    refs=json.loads(body)['sources']
    require(len(refs)==216,'archive count')
    return refs

def location(symbol,minutes,year,month):
    if minutes==5:
        base=D.parents[1]/'pip-eight-evidence'/'sibling-archive'
    elif symbol=='BTC':
        base=D.parents[1]/'pip-eight-evidence'/'macro-archive'
    else:
        base=D.parent/'architecture'/'archive'
    unit='5m' if minutes==5 else '1h'
    return base/f'{symbol}USDT-{unit}-{year}-{month:02d}.zip'

def price(value):
    whole,_,frac=value.partition(b'.')
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac)>18:
        raise ValueError('noncanonical price')
    return int(whole+frac.ljust(18,b'0'))

class Hour(NamedTuple):
    op:int
    lo:int
    close:int
    first:int
    low_min:int
    last:int

def merge(bars):
    if not bars:
        return None
    # Each item is the native opening minute, open, high, low, close.
    if any(not 0<l<=min(o,c)<=max(o,c)<=h for _,o,h,l,c in bars):
        return None
    low,when=min((x[3],x[0])for x in bars)
    return Hour(bars[0][1],low,bars[-1][4],bars[0][0],when,bars[-1][0])

def hours(sym,minutes,refs,seen):
    out=[]
    for year,month in MONTHS:
        archive=location(sym,minutes,year,month)
        key=archive.name
        require(key in refs and key not in seen,'unlisted or duplicate source')
        expected,filename=Path(str(archive)+'.CHECKSUM').read_text('ascii').strip().split()
        require(filename==key and expected==refs[key]['sha256'],'checksum identity')
        with archive.open('rb') as stream:
            h=sha256()
            while chunk:=stream.read(65536):
                h.update(chunk)
            require(h.hexdigest()==expected,'checksum failure')
        stride=minutes*60*10**6
        expected_start=int(datetime(year,month,1,tzinfo=timezone.utc).timestamp())*10**6
        native=monthrange(year,month)[1]*24*60//minutes
        width=60//minutes
        n=0
        bars=[]
        with ZipFile(archive) as z:
            require(z.namelist()==[archive.stem+'.csv'],'member identity')
            with z.open(archive.stem+'.csv') as rows:
                for line in rows:
                    items=line.rstrip(b'\r\n').split(b',')
                    first=expected_start+n*stride
                    require(len(items)==12 and int(items[0])==first and int(items[6])==first+stride-1,'time grid')
                    idx=n%width
                    n+=1
                    if first>=INITIAL+HOURS*3_600_000_000:
                        continue
                    if idx==0:
                        require(first==INITIAL+len(out)*3_600_000_000,'hour chronology')
                        bars=[]
                    trades=int(items[8])
                    require(trades>=0,'negative trade count')
                    if trades:
                        try:
                            o,h,l,c=map(price,items[1:5])
                            bars.append((idx*minutes,o,h,l,c))
                        except ValueError:
                            bars.append((idx*minutes,0,0,0,0))
                    if idx==width-1:
                        out.append(merge(bars))
        require(n==native==refs[key]['rows'],'archive length')
        seen[key]=n
    require(len(out)==HOURS,'incorrect series length')
    return out
