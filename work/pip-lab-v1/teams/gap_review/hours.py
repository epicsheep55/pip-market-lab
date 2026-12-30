"""Classify source rows and exact UTC slots separately. Never assemble a price."""
from array import array
from collections import Counter
from datetime import UTC,datetime
from decimal import Decimal
from itertools import groupby
from pathlib import Path
import re
from zipfile import ZipFile
from seal import A,B,OLD,WORK,check,digest,read,rows,ROOT_PINS

GROUPS={"earlier":("2018-01","2018-02","2020-01","ADA BCH BTC ETH LTC XEM XRP"),
        "legacy":("2020-01","2020-02","2024-02","BCH BNB BTC EOS ETH LTC XRP")}
FOCUS={"earlier":("BTCUSDT","2018-10-19T06:00:00Z"),"legacy":("XRPUSDT","2020-02-09T02:00:00Z")}
MS=3600000
CODES={"A":"valid","C":"checksum_404","F":"zip_404","N":"no_exact_open","R":"reversed",
       "O":"overlap","P":"truncated","Z":"zero_trades","V":"zero_volume","X":"inconsistent"}
FIELDS=re.compile(rb"[0-9]{1,20}(?:\.[0-9]{1,24})?")
VALID=ord("A")
UNVERIFIED=b"CF"
def epoch(ym):return int(datetime.fromisoformat(ym+"-01").replace(tzinfo=UTC).timestamp())
def iso(t):return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
def calendar(start,end):
    while start<end:
        y,m=map(int,start.split("-"))
        nxt=f"{y+m//12}-{1+m%12:02d}"
        yield start,nxt
        start=nxt

def source_map(group):
    if group=="earlier":
        doc=read(A/"Archives.json")
        check(doc["pin"]==ROOT_PINS[A/"Protocol.json"],"A source pin")
        inventory={(r["symbol"],r["month"]):r for r in rows(OLD/"inventory.csv")}
        check(len(inventory)==len(doc["files"])==168,"A count")
        for p in doc["files"]:
            s,m=p["symbol"],p["month"]
            previous=inventory.pop((s,m))
            path=A/"archive"/f"{s}-1h-{m}.zip"
            md=path.with_suffix(".zip.meta")
            check(digest(md)==previous["meta_sha256"] and read(md)==p,"A receipt")
            if p["status"]=="unavailable":
                check(p["http"]==404 and p["file"] in ("checksum","archive"),"A 404")
                status="checksum_404" if p["file"]=="checksum" else "zip_404"
                check(previous["availability"]==status,"A coverage")
                yield s,m,None,status,"","",previous
            else:
                check(p["status"]=="verified" and p["meta"]["sha256"]==previous["sha256"],"A archive")
                yield s,m,path,"verified",previous["sha256"],previous["checksum_sha256"],previous
        check(not inventory,"A omissions")
    else:
        for r in rows(B/"sources.csv"):
            p=WORK/r["path"]
            check(p.parent in (WORK/"pip-leap"/"architecture"/"origins"/"archive",
                  WORK/"pip-leap"/"architecture"/"origins"/"quarantine",WORK/"pip-eight-evidence"/"macro-archive"),"B source folder")
            sym,month=p.stem.split("-1h-")
            yield sym,month,p,"verified",r["archive_sha256"],r["checksum_sha256"],r


def validate(path,sha,side,lo,hi):
    ck=path.with_suffix(".zip.CHECKSUM")
    check(digest(path)==sha and digest(ck)==side and ck.read_text("ascii").split()==[sha,path.name],"checksum")
    raw=[]
    with ZipFile(path) as z:
        check(z.namelist()==[path.stem+".csv"] and 0<=z.infolist()[0].file_size<=350000,"source member")
        last=lo-1
        with z.open(z.namelist()[0]) as f:
            for line in f:
                parts=line.rstrip(b"\r\n").split(b",")
                check(len(parts)==12 and len(line)<=640 and all(x.isdigit() and len(x)<=18 for x in (parts[0],parts[6],parts[8])),
                      "clock schema")
                t,u,c=map(int,(parts[0],parts[6],parts[8]))
                check(last<t<hi and u<t+MS,"order/range",path.name,t,u)
                last=t
                raw.append((t,u,c,parts))
    check(len(raw)<=(hi-lo)//MS,"month count")
    return raw


def conflicts(raw):
    overlaps=set()
    for i,(t,u,_,_) in enumerate(raw):
        if u<t:continue
        j=i+1
        while j<len(raw) and raw[j][0]<=u:
            if raw[j][0]<=raw[j][1]:overlaps.update((i,j))
            j+=1
    return overlaps


def classify_record(row,overlap,earlier):
    t,end,n,cells=row
    if end<t:return "reversed"
    if overlap:return "overlap"
    if t%MS:return "shifted"
    if end+1!=t+MS:return "truncated"
    numbers=[cells[i] for i in (1,2,3,4,5,7,9,10)]
    check(all(FIELDS.fullmatch(p) for p in numbers),"number schema")
    o,hi,lo,c,v,q,b,take=(Decimal(f.decode()) for f in numbers)
    if n==0:return "zero_trades"
    if not v or not q:return "zero_volume"
    if not (0<lo<=min(o,c)<=max(o,c)<=hi and b<=v and take<=q
        and lo*v*Decimal(".999")<=q<=hi*v*Decimal("1.001")):return "inconsistent"
    if earlier and (bool(b)!=bool(take) or (b>0 and not lo*b*Decimal(".999")<=take<=hi*b*Decimal("1.001"))
        or any(Decimal(str(float(p)))!=p for p in (o,hi,lo,c))):return "inconsistent"
    return "valid"


def support_class(n,missing):
    check(0<=missing<=n<=7,"breadth")
    if n==0:return "no_support"
    if missing==0:return "clear"
    if n<3:return "thin"
    if n==missing:return "common"
    return "isolated" if missing==1 else "shared"


def episodes(tags,lo,hi):
    start=lo
    for category,block in groupby(tags[lo:hi]):
        length=sum(1 for _ in block)
        yield category,start,start+length
        start+=length
    check(start==hi,"run partition")


class History:
    def __init__(self,group,tables):
        self.group=group
        first,test,stop,assets=GROUPS[group]
        self.symbols=tuple(q+"USDT" for q in assets.split())
        self.start=epoch(first)
        self.n=self.slot(epoch(stop))
        self.first=self.slot(epoch(test))
        self.state={s:bytearray(self.n) for s in self.symbols}
        self.raw={s:bytearray(self.n) for s in self.symbols}
        self.trades={s:array("q",[-1])*self.n for s in self.symbols}
        self.files=Counter()
        self.record_totals=Counter()
        self.checksums=Counter()
        self.omitted=[]
        self.bounds={}
        self.tables=tables
        expected={(s,m):self.slot(epoch(n)) for m,n in calendar(first,stop) for s in self.symbols}
        prior={}
        for s,ym,path,status,h,sc,prev in source_map(group):
            a=self.slot(epoch(ym))
            b=expected.pop((s,ym))
            begin,end=self.ts(a)*1000,self.ts(b)*1000
            mask=self.state[s]
            self.files[status]+=1
            self.checksums[status]+=b-a
            counts=Counter()
            if path is None:
                mask[a:b]=(b"C" if status=="checksum_404" else b"F")*(b-a)
            else:
                check(path.name==f"{s}-1h-{ym}.zip","identity")
                raw=validate(path,h,sc,begin,end)
                if not raw:self.files["empty_verified"]+=1
                else:
                    check(prior.get(s,-1)<raw[0][0],"cross-file overlap")
                    prior[s]=max(r[1] for r in raw)
                mask[a:b]=b"N"*(b-a)
                bad=conflicts(raw)
                for j,record in enumerate(raw):
                    t,u,n,cells=record
                    why=classify_record(record,j in bad,group=="earlier")
                    counts[why]+=1
                    self.record_totals["source_records"]+=1
                    self.record_totals["zero_count_all_records"]+=int(n==0)
                    self.record_totals["zero_volume_all_records"]+=int(Decimal(cells[5].decode())==0 or Decimal(cells[7].decode())==0)
                    self.record_totals[why]+=1
                    if why!="valid":
                        self.omitted.append((s,ym,t,u,why))
                        tables["rejected"].add(group=group,symbol=s,month=ym,start_ms=t,close_ms=u,
                                               reason=why,trades=n,exact_open=int(t%MS==0))
                    # These indices only mark physical intersection. No trade is moved to a clock hour.
                    i0,i1=(t-self.start*1000)//MS,(u-self.start*1000)//MS
                    if u>=t:
                        for i in range(i0,min(i1+1,self.n)):self.raw[s][i]+=1
                    if t%MS==0:
                        check(mask[i0]==ord("N"),"exact duplicate")
                        mask[i0]=ord(next(k for k,v in CODES.items() if v==why))
                        self.trades[s][i0]=n
                if group=="earlier":
                    labels=dict(valid="kept",truncated="partial",shifted="unaligned",overlap="overlap",inconsistent="inconsistent")
                    check(all(counts[k]==int(prev[col]) for k,col in labels.items()) and len(raw)==int(prev["supplied"])
                          and counts["zero_trades"]+counts["zero_volume"]==int(prev["inactive"]),"A counts",s,ym)
                else:
                    check(counts["valid"]==int(prev["valid"]) and counts["truncated"]+counts["reversed"]==int(prev["invalid"]) and
                          b-a-len(raw)==int(prev["absent"]) and counts["zero_volume"]+counts["zero_trades"]==int(prev["inactive"]),
                          "B counts",s,ym)
            tables["sources"].add(group=group,symbol=s,month=ym,status=status,sha256=h,checksum_sha256=sc,hours=b-a,
                    rows=sum(counts.values()) if path else None,valid=counts["valid"],shifted=counts["shifted"],
                    overlap=counts["overlap"],truncated=counts["truncated"],reversed=counts["reversed"],zero_trades=counts["zero_trades"],
                    zero_volume=counts["zero_volume"],inconsistent=counts["inconsistent"])
        check(not expected,"missing receipt keys")
        for s,mask in self.state.items():
            check(0 not in mask,"unassigned hour")
            a,b=mask.find(b"A"),mask.rfind(b"A")
            self.bounds[s]=(a,b)
            tables["symbols"].add(group=group,symbol=s,first_valid=self.utc(a) if a>=0 else None,
                last_valid=self.utc(b) if b>=0 else None,valid=mask.count(b"A"),
                no_file=mask.count(b"C")+mask.count(b"F"),exact_opens=sum(v>=0 for v in self.trades[s]))
        self.confirm()
        self.tags=[self.detect(i)[0] for i in range(self.n)]

    def slot(self,t):
        i,left=divmod(t-self.start,3600)
        check(left==0,"slot precision")
        return i

    def ts(self,i):return self.start+3600*i
    def utc(self,i):return iso(self.ts(i))
    def valid(self,s,i):return self.state[s][i]==VALID
    def stored(self,s,i):return self.state[s][i] not in UNVERIFIED
    def active(self,s,i):return self.stored(s,i) and self.bounds[s][0]<=i<=self.bounds[s][1]
    def label(self,s,i):
        state=CODES[chr(self.state[s][i])]
        if state=="no_exact_open":return "no_raw_interval" if not self.raw[s][i] else "shift_intersects"
        return state

    def detect(self,i):
        members=tuple(s for s in self.symbols if self.active(s,i))
        missing=tuple(s for s in members if not self.valid(s,i))
        return support_class(len(members),len(missing)),members,missing

    def confirm(self):
        if self.group=="earlier":
            expected=[(r["symbol"],r["month"],int(r["open_ms"]),int(r["close_ms"]),
                    {"partial":"truncated","unaligned":"shifted"}.get(r["reason"],r["reason"]))
                      for r in rows(OLD/"omitted_records.csv")]
            check(expected==self.omitted,"A row reasons")
            expected={s:bytearray(b"A"*self.n) for s in self.symbols}
            for r in rows(OLD/"unavailable.csv"):
                i=self.slot(int(datetime.fromisoformat(r["from"]).timestamp()))
                k={"checksum_404":"C","archive_404":"F","missing":"N","partial":"P","overlap":"O","inconsistent":"X","inactive":"Z"}[r["reason"]]
                n=int(r["hours"])
                expected[r["symbol"]][i:i+n]=k.encode()*n
            check(self.state==expected,"A prior masks")
        else:
            gap={(r["symbol"],self.slot(int(r["t"]))):r["reason"] for r in rows(B/"outages.csv")}
            actual={(s,i):{"N":"absent","P":"invalid_close_time","R":"invalid_close_time","Z":"inactive","V":"inactive"}[chr(v)]
                    for s,flags in self.state.items() for i,v in enumerate(flags) if v!=VALID}
            check(actual==gap,"B prior masks")
