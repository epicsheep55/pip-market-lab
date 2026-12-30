"""Rebuild the two hourly baskets, then derive the same-leader inputs without peeking."""
from datetime import UTC,datetime
from decimal import Decimal
from pathlib import Path
from struct import Struct
from zipfile import ZipFile
import csv
import json
import math
import re
import sys
from seal import HERE,HOLD,WORK,FRESH,LEGACY,ORIGIN,read,digest,check,source

# Ensure the only external executable modules are the sealed PIP-45 engine and its seal.
source()
sys.path.insert(0,str(HOLD))
import score as engine
import freeze as prior_seal
sys.path.pop(0)
check(Path(engine.__file__)==HOLD/"score.py" and Path(prior_seal.__file__)==HOLD/"freeze.py","module identity")

SYMBOLS=dict(earlier=tuple(s+"USDT" for s in "ADA BCH BTC ETH LTC XEM XRP".split()),
             legacy=tuple(s+"USDT" for s in "BCH BNB BTC EOS ETH LTC XRP".split()))
BOUNDS=dict(earlier=("2018-01","2018-02","2020-01"),legacy=("2020-01","2020-02","2024-02"))
BAR=Struct("<7d")
VALUE=Struct("<d")
EMPTY=b"\x00"*BAR.size
H=3600
PATTERN=re.compile(rb"[0-9]{1,20}(?:\.[0-9]{1,19})?")


def iso(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t is not None else ""


def epoch(ym):
    return int(datetime.fromisoformat(ym+"-01").replace(tzinfo=UTC).timestamp())


def following(ym):
    y,m=map(int,ym.split("-"))
    return f"{y+m//12}-{m%12+1:02d}"


def months(start,stop):
    while start<stop:
        yield start
        start=following(start)


def windows(group):
    _,start,end=BOUNDS[group]
    yield ("full",start,end)
    for y in range(int(start[:4]),int(end[:4])+1):
        a,b=max(start,f"{y}-01"),min(end,f"{y+1}-01")
        if a<b:yield ("year-"+str(y),a,b)
    if group=="legacy":
        yield ("phase-1",start,"2022-02")
        yield ("phase-2","2022-02",end)
    for ym in months(start,end):yield ("month-"+ym,ym,following(ym))


def legacy_input(x):
    """Validate every byte source against the original manifest, activity and absence table."""
    receipt=read(LEGACY/"results"/"receipt.json")
    sources=list(csv.DictReader((LEGACY/"results"/"sources.csv").read_text("ascii").splitlines()))
    old={r["file"]:r for r in read(ORIGIN/"manifest.json")}
    defects={(r["symbol"],int(r["t"])):r["reason"] for r in csv.DictReader(
        (LEGACY/"results"/"outages.csv").read_text("ascii").splitlines())}
    check(len(sources)==len(old)==343 and len(defects)==272,"legacy scope")
    base=bytearray(x.n*7*BAR.size)
    positions={(s,ym) for s in x.symbols for ym in months("2020-01","2024-02")}
    gaps={}
    for r in sources:
        path=WORK/r["path"]
        check(path.is_relative_to(WORK) and path.parent in (ORIGIN/"quarantine",ORIGIN/"archive",WORK/"pip-eight-evidence"/"macro-archive"),"path")
        file=path.name
        meta=old[file]
        sym,ym=meta["symbol"],meta["month"]
        check(file==f"{sym}-1h-{ym}.zip" and (sym,ym) in positions,"source")
        positions.remove((sym,ym))
        side=path.with_suffix(".zip.CHECKSUM")
        check(digest(path)==r["archive_sha256"]==meta["sha256"] and digest(side)==r["checksum_sha256"]
              and side.read_text("ascii").split()==[meta["sha256"],file],"legacy pair")
        a,b=x.index(ym),x.index(following(ym))
        check(b-a==meta["hours"],"bars")
        j=x.symbols.index(sym)
        offset=x.n*j
        last=a-1
        invalid=[]
        count=0
        with ZipFile(path) as z:
            check(z.namelist()==[file[:-4]+".csv"] and z.infolist()[0].file_size<=350000,"member")
            with z.open(z.namelist()[0]) as src:
                for line in src:
                    cells=line.rstrip(b"\r\n").split(b",")
                    check(len(cells)==12 and all(PATTERN.fullmatch(n) for n in cells),"source record")
                    begin,end,n=map(int,(cells[0],cells[6],cells[8]))
                    i,res=divmod(begin-1000*x.start,1000*H)
                    check(res==0 and last<i<b,"clock")
                    for h in range(last+1,i):gaps[sym,x.mark(h)]="absent"
                    last=i
                    if end-begin!=H*1000-1:
                        gaps[sym,x.mark(i)]="invalid_close_time"
                        invalid.append([begin,end])
                        continue
                    o,hi,lo,c,v,q,volb,qb=(float(cells[k]) for k in (1,2,3,4,5,7,9,10))
                    check(0<lo<=min(o,c)<=max(o,c)<=hi and min(v,q,n)>0 and 0<=volb<=v and 0<=qb<=q
                          and lo*v*.999<=q<=hi*v*1.001,"activity")
                    BAR.pack_into(base,(offset+i)*BAR.size,o,hi,lo,c,q,n,qb)
                    count+=1
        for h in range(last+1,b):gaps[sym,x.mark(h)]="absent"
        check(count==int(r["valid"])==meta["bars"] and invalid==meta.get("invalid_intervals_ms",[])
              and len(invalid)==int(r["invalid"]) and b-a-count-len(invalid)==int(r["absent"]),
              "coverage identity",file)
    check(gaps==defects and not positions and x.n*7-len(gaps)==receipt["valid_bars"],"legacy gap identity")
    return base


def rank(block):
    """A list of None for absent inputs or (week, three days) for observed names."""
    valid={j for j,pair in enumerate(block) if pair is not None}
    leaders=sorted((-(w+.5*d),j) for j,v in enumerate(block) if v for w,d in (v,) if w>0 and d>0)
    return valid,tuple(j for _,j in leaders)


class History:
    def __init__(self,group):
        self.group=group
        self.symbols=SYMBOLS[group]
        init,first,last=BOUNDS[group]
        self.start=epoch(init)
        self.n=(epoch(last)-self.start)//H
        check(self.symbols==tuple(sorted(self.symbols)) and self.n%24==0,"alphabet and calendar")
        self.buf=(FRESH/"hours.bin").read_bytes() if group=="earlier" else legacy_input(self)
        check(len(self.buf)==7*self.n*BAR.size,"tape size")
        self.valid=[]
        for j in range(7):
            mask=bytearray()
            for i in range(self.n):
                offset=(j*self.n+i)*BAR.size
                v=BAR.unpack_from(self.buf,offset)
                active=v[0]>0
                check((0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] and min(v[4],v[5])>0)
                      if active else self.buf[offset:offset+BAR.size]==EMPTY,"invalid placeholder")
                mask.append(active)
            self.valid.append(mask)
        self.reviews={}
        self.strict={}
        if group=="legacy":
            for row in csv.DictReader((LEGACY/"results"/"coverage.csv").read_text("ascii").splitlines()):
                ym=row["month"]
                a,b=self.index(ym),self.index(following(ym))
                warm={i for i in range(a-224,a) for mask in self.valid if not mask[i]}
                bad={i for i in range(a,b) for mask in self.valid if not mask[i]}
                check(len(warm)==int(row["missing_warmup_hours"]) and len(bad)==int(row["missing_test_hours"])
                      and str(not (warm or bad))==row["covered"],"strict subset",ym)
                self.strict[ym]=not (warm or bad)
            check(len(self.strict)==48 and sum(self.strict.values())==28,"strict coverage")
        else:
            check({sym:sum(self.valid[j]) for j,sym in enumerate(self.symbols)}==read(FRESH/"Prepared.json")["rows"],"coverage")
        for i in range(self.index(first),self.n,6):
            values=[self.inputs(j,i) for j in range(7)]
            self.reviews[i]=rank(values)
        if group=="earlier":
            with (FRESH/"available.jsonl").open("rb") as features:
                for line,i in zip(features,self.reviews,strict=True):
                    hour,_,data,flags=json.loads(line)
                    check(hour==i and len(data)==len(flags)==7,"original review")
                    for j,v in enumerate(data):
                        check(self.inputs(j,i)==(None if v is None else (v[4],v[3])),"previous 168 closes")
        self.touch_mismatches=set()

    def inputs(self,j,i):
        check(168<=i<self.n and i%6==0,"lookback")
        if self.valid[j].count(0,i-168,i):return None
        last=self.price(j,i-1,3)
        return last/self.price(j,i-168,3)-1,last/self.price(j,i-73,3)-1

    def price(self,j,i,field=0):
        check(0<=j<7 and 0<=i<self.n and field in (0,2,3),"price coordinate")
        return VALUE.unpack_from(self.buf,(j*self.n+i)*BAR.size+8*field)[0]

    def mark(self,i):
        return self.start+H*i

    def index(self,ym):
        return (epoch(ym)-self.start)//H

    def check_stop(self,j,first,last):
        # Only near-equality can differ between the stored floating and decimal tests.
        price=self.price(j,first)
        trigger=.85*price
        for i in range(first,last):
            low=self.price(j,i,2)
            check(low>0,"missing held price")
            if math.isclose(low,trigger,rel_tol=1e-12):
                if (low<=trigger)!=(Decimal(str(low))*100<=Decimal(str(price))*85):
                    self.touch_mismatches.add((self.symbols[j],self.mark(first),self.mark(i)))

    def describe(self,a,b):
        adequate=sum(len(self.reviews[i][0])>=4 for i in range(a,b,6))
        avail=sum(bool(self.reviews[i][1]) and len(self.reviews[i][0])>=4 for i in range(a,b,6))
        return dict(planned_reviews=(b-a)//6,four_histories=adequate,leader_reviews=avail,
                    absent_asset_hours=sum(m.count(0,a,b) for m in self.valid),
                    missing_btc_hours=self.valid[self.symbols.index("BTCUSDT")].count(0,a,b))
