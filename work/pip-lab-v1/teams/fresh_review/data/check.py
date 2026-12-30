"""Independent, offline PIP-36 data checker. No scorer or trade result is read."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
from struct import Struct
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
FRESH=LAB/"fresh2"
PIN="e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff"
DIAGNOSTIC="4e040b57a38af99b1f86efb12d95aed406b575af67b8038831523ff6362225d1"
ORIGINAL="3afac86bd853dfacb8c57ea2af858c57e0dad1b74af53316563daa2380adfe3f"
STUDY="318c44d95bfd8beed5d895aa7e8dc7b6ed6a95667db89ea01eeb58fc581689d4"
INDEX="ed24e872f51887dfff302648fb2f477b8d08767c299e235f5847c8631e45e8ed"
SYMBOLS=("ADAUSDT","BCHUSDT","BTCUSDT","ETHUSDT","LTCUSDT","XEMUSDT","XRPUSDT")
MONTHS=tuple(f"{y}-{m:02d}" for y in (2018,2019) for m in range(1,13))
DURATIONS=(12,24,48,96)
UTC=timezone.utc
ORIGIN=datetime(2018,1,1,tzinfo=UTC)
START=int(ORIGIN.timestamp())
HOUR=3600
MS=HOUR*1000
BAR=Struct("<7d")
DIGITS=re.compile(rb"[0-9]{1,18}")
PRICE=re.compile(rb"[0-9]{1,20}(?:\.[0-9]{1,24})?")
CODE={ord("C"):"checksum_404",ord("A"):"archive_404",ord("M"):"missing",
      ord("O"):"overlap",ord("X"):"inconsistent",ord("P"):"partial",ord("I"):"inactive",ord("V"):"valid"}
VALID=ord("V")


def offset(ym):
    return (datetime.fromisoformat(ym+"-01").replace(tzinfo=UTC)-ORIGIN).days*24


def utc(i):
    return datetime.fromtimestamp(START+HOUR*i,UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


BOUNDARIES=tuple(offset(ym) for ym in (*MONTHS,"2020-01"))
FIRST,END=BOUNDARIES[1],BOUNDARIES[-1]
DECISIONS=range(FIRST,END,6)


def check(condition,*details):
    if not condition:
        raise ValueError(details)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path,maxbytes):
    check(path.resolve()==path and path.is_file() and not path.is_symlink(), "unsafe input",path.name)
    check(0<path.stat().st_size<=maxbytes,"size",path.name)
    return path.read_bytes()


def load(data):
    def distinct(kv):
        result=dict(kv)
        check(len(kv)==len(result),"duplicate JSON key")
        return result
    def reject(raw):
        raise ValueError("non-finite number")
    return json.loads(data,object_pairs_hook=distinct,parse_constant=reject)


def original():
    fresh=LAB/"fresh"
    raw=checked(fresh/"Protocol.json",5000)
    check(digest(raw)==ORIGINAL,"protocol pin")
    frozen=load(raw);design=frozen["design"]
    check(tuple(design["roster"])==SYMBOLS and tuple(design["dates"])==MONTHS,"scope changed")
    check(sorted(set(design["holds"]))==list(DURATIONS) and design["index_source"]==INDEX,"coverage assumptions")
    check(design["files"]["Study.md"]==STUDY==digest(checked(fresh/"Study.md",50000)),"study pin")
    check((FIRST,END,len(DECISIONS))==(744,17520,2796),"calendar")
    return frozen


def sealed():
    historical=original()
    data=checked(FRESH/"Protocol.json",5000)
    check(digest(data)==PIN,"amended protocol pin")
    frozen=load(data)
    for key,value in historical["design"].items():
        if key!="files":check(frozen["design"][key]==value,"changed scope",key)
    for name,h in frozen["design"]["files"].items():
        check(digest(checked(FRESH/name,200000))==h,"sealed file",name)
    return frozen


def filename(sym,ym):
    check(sym in SYMBOLS and ym in MONTHS,"unfrozen pair",sym,ym)
    return f"{sym}-1h-{ym}.zip"


def parse_record(fields):
    check(len(fields)==12 and all(DIGITS.fullmatch(fields[j]) for j in (0,6,8)),"record layout")
    t,close,n=map(int,(fields[0],fields[6],fields[8]))
    check(t<=close<t+MS,"reversed or excessive interval",t,close)
    if t%MS:
        return t,None,None
    if close+1!=t+MS:
        return t,ord("P"),None
    nums=[fields[j] for j in (1,2,3,4,5,7,9,10)]
    check(all(PRICE.fullmatch(k) for k in nums),"decimal layout",t)
    o,high,low,c,vol,q,taker,buy=(Decimal(v.decode("ascii")) for v in nums)
    check(0<low<=o<=high and low<=c<=high and taker<=vol and buy<=q,"bounds",t)
    if n==0 or not vol or not q:
        return t,ord("I"),None
    with localcontext() as context:
        context.prec=96
        if (any(Decimal(str(float(x)))!=x for x in (o,high,low,c))
            or bool(taker)!=bool(buy) or (taker and not low*taker*Decimal("0.999")<=buy<=high*taker*Decimal("1.001"))):
            return t,ord("X"),None
        check(low*vol*Decimal("0.999")<=q<=high*vol*Decimal("1.001"),"volume consistency",t)
    return t,VALID,BAR.pack(o,high,low,c,q,n,buy)


def inspect_archive(sym,ym,raw,sidecar,clock=None,clock_only=False):
    """No rounding. Only a matching, full UTC interval can populate a slot."""
    name=filename(sym,ym)
    check(50<=len(raw)<=250000 and 70<=len(sidecar)<=256,"archive size")
    h=digest(raw)
    check(sidecar.decode("ascii").split()==[h,name],"checksum mismatch",name)
    k=MONTHS.index(ym)
    lo,hi=BOUNDARIES[k:k+2]
    flags=bytearray(b"M"*(hi-lo))
    bars=None if clock_only else bytearray((hi-lo)*BAR.size)
    lower=(START+lo*HOUR)*1000
    upper=(START+hi*HOUR)*1000
    prev=lower-1
    supplied=0
    omitted=[]
    with ZipFile(BytesIO(raw)) as z:
        check(z.namelist()==[name[:-4]+".csv"],"archive member",name)
        item=z.infolist()[0]
        check(not item.flag_bits&1 and item.compress_type in (ZIP_DEFLATED,ZIP_STORED)
              and 0<item.file_size<=350000 and item.header_offset==0,"unsafe member",name)
        check((item.external_attr>>16)&0o170000 != 0o120000,"symbolic link")
        entries=[]
        with z.open(item) as f:
            for line in f:
                check(len(line)<=640 and line.isascii(),"record length or characters")
                fields=line.rstrip(b"\r\n").split(b",")
                check(len(fields)==12 and all(DIGITS.fullmatch(fields[j]) for j in (0,6,8)),"schema")
                t,close=int(fields[0]),int(fields[6])
                check(prev<t<upper and t<=close<t+MS,"outside month, duplicate, order or boundary",name,t,close)
                prev=t
                entries.append((t,close,fields))
    supplied=len(entries)
    check(0<supplied<=hi-lo,"empty or excessive input",name)
    if clock is not None:
        # If a shifted final interval crosses into a second archive, do not
        # certify either partition. One-file exclusions cannot resolve that.
        check(clock.get(sym,-1)<entries[0][0],"overlap between archives",name)
        clock[sym]=max(end for _,end,_ in entries)
    # Inclusive source endpoints. Check every conflicting pair, including nested or chained records.
    reject=set()
    for j,(t,close,_) in enumerate(entries):
        other=j+1
        while other<supplied and entries[other][0]<=close:
            reject.update((j,other))
            other+=1
    for j,(t,close,fields) in enumerate(entries):
        if j in reject:
            kind,data=ord("O"),None
        elif clock_only:
            # No numeric price, activity or quantity field is interpreted.
            data=None
            kind=None if t%MS else VALID if close-t==MS-1 else ord("P")
        else:
            _,kind,data=parse_record(fields)
        if kind!=VALID:
            reason="unaligned" if kind is None else CODE[kind]
            omitted.append((sym,ym,t,close,reason))
        if t%MS:continue
        i=(t-lower)//MS
        check(flags[i]==ord("M"),"duplicate UTC slot")
        flags[i]=kind
        if data is not None:
            pos=i*BAR.size
            bars[pos:pos+BAR.size]=data
    drops=Counter(r[-1] for r in omitted)
    kept=flags.count(b"V")
    meta=dict(sha256=h,hours=hi-lo,supplied=supplied,kept=kept,missing=hi-lo-kept,
              **{k:drops[k] for k in ("inactive","partial","unaligned","overlap","inconsistent")})
    check(kept+sum(drops.values())==supplied,"partition")
    return flags,bars,meta,omitted


def observations(data):
    raw=load(data)
    check(raw["name"]=="Fear and Greed Index" and raw["metadata"]["error"] is None,"index source")
    values={}
    count=Counter()
    for p in raw["data"]:
        t,v=p["timestamp"],p["value"]
        check(isinstance(t,str) and isinstance(v,str) and t.isascii() and v.isascii()
              and t.isdecimal() and v.isdecimal(),"index syntax")
        t=int(t);v=int(v)
        check(0<=v<=100,"index value",v)
        if START<=t<START+HOUR*END:
            day=datetime.fromtimestamp(t,UTC).date().isoformat()
            count[day]+=1
            values[day]=v if count[day]==1 else None
    return values


def prior_day(i,values):
    date=datetime.fromtimestamp(START+i*HOUR,UTC).date()
    previous=date.fromordinal(date.toordinal()-1).isoformat()
    return previous,values.get(previous)


class Feed:
    def __init__(self):
        self.state={s:bytearray(END) for s in SYMBOLS}
        self.price=bytearray(END*BAR.size*len(SYMBOLS))

    def assign(self,sym,k,flags,payload):
        lo,hi=BOUNDARIES[k:k+2]
        check(len(flags)==hi-lo and all(c in CODE for c in flags),"month states")
        check(not any(self.state[sym][lo:hi]),"duplicate month")
        self.state[sym][lo:hi]=flags
        if payload is not None:
            check(len(payload)==len(flags)*BAR.size,"month bytes")
            pos=(SYMBOLS.index(sym)*END+lo)*BAR.size
            self.price[pos:pos+len(payload)]=payload

    def bar(self,sym,i):
        check(0<=i<END and self.state[sym][i]==VALID,"read missing or out-of-scope price",sym,i)
        return BAR.unpack_from(self.price,(SYMBOLS.index(sym)*END+i)*BAR.size)

    def eligible(self,sym,i):
        return 168<=i<END and self.state[sym].count(b"V",i-168,i)==168

    def exposure(self,sym,i,delay,duration,stop):
        """Hypothetical span only. No signal scoring, order selection or P&L."""
        check(delay in (1,2) and duration in DURATIONS and FIRST<=i<stop<=END and i%6==0,"exposure grid")
        a=i+delay
        end=a+duration
        if end>=stop:return "window_end",None
        valid=self.state[sym]
        if valid[a]!=VALID:return "missing_entry",a
        trigger=Decimal("0.85")*Decimal(str(self.bar(sym,a)[0]))
        for j in range(a,end):
            if valid[j]!=VALID:return "missing_held",j
            if Decimal(str(self.bar(sym,j)[2]))<=trigger:return "observable_stop",j
        return ("observable_exit" if valid[end]==VALID else "missing_exit"),end


def indicators(feed,sym,i):
    """Verify prepared input histories without selecting any strategy or signal."""
    if not feed.eligible(sym,i):return None
    rows=[feed.bar(sym,j) for j in range(i-168,i)]
    closes=[b[3] for b in rows]
    last=closes[-1]
    avg=lambda block:math.fsum(block)/len(block)
    base=avg(closes[-24:])
    sigma=math.sqrt(math.fsum((p-base)**2 for p in closes[-24:])/24)
    move=[b-a for a,b in zip(closes[-15:-1],closes[-14:])]
    total=math.fsum(abs(v) for v in move)
    vol=math.fsum(b[4] for b in rows[-6:])
    quiet=math.fsum(b[4] for b in rows[-30:-6])
    noise=math.fsum(abs(b[3]/b[0]-1) for b in rows[-48:-24])/24
    returns=[last/closes[k]-1 for k in (-2,-7,-25,-73,0)]
    return returns+[last/max(r[1] for r in rows[-25:-1])-1,4*vol/quiet,
                    math.fsum(b[6] for b in rows[-6:])/vol,noise,
                    math.fsum(x for x in move if x>0)/total if total else .5,
                    last/base-1,(last-base)/sigma if sigma else 0.0,
                    avg(closes[-8:])/base-1,avg(closes[-9:-1])/avg(closes[-25:-1])-1,
                    math.fsum(r[4] for r in rows[-24:])]


def cap15(feed,sym,i):
    if not feed.eligible(sym,i):return False
    # Endpoints and sums are decimal values represented by the normalized input tape.
    def d(j,k):return Decimal(str(feed.bar(sym,j)[k]))
    opening=d(i-7,3)
    latest=d(i-1,3)
    q=sum(d(j,4) for j in range(i-6,i))
    old=sum(d(j,4) for j in range(i-30,i-6))
    takers=sum(d(j,6) for j in range(i-6,i))
    return (0 < (latest-opening)*100 <= opening*8 and
            q*24 >= old*9 and takers*20 > q*11)


def btc_intervals(feed):
    flags=feed.state["BTCUSDT"]
    windows=[("whole",FIRST,END),("2018",FIRST,offset("2019-01")),("2019",offset("2019-01"),END)]
    windows.extend((ym,BOUNDARIES[k],BOUNDARIES[k+1]) for k,ym in enumerate(MONTHS) if k)
    for label,start,finish in windows:
        for delay in (1,2):
            a,b=start+delay,finish-1
            first_gap=next((j for j in range(a,b+1) if flags[j]!=VALID),None)
            missing=(b-a+1)-flags.count(b"V",a,b+1)
            endpoints=flags[a]==flags[b]==VALID
            yield (label,delay,utc(a),utc(b),endpoints,missing==0,missing,utc(first_gap) if first_gap is not None else "")


def coverage(feed,mood,prepared=None):
    months={ym:[0,0] for ym in MONTHS[1:]}
    histories=Counter()
    lagged=[]
    if prepared is not None:prepared=iter(prepared)
    for i in DECISIONS:
        prior,value=prior_day(i,mood)
        ym=utc(i)[:7]
        active=[s for s in SYMBOLS if feed.eligible(s,i)]
        months[ym][0]+=len(active)>=4
        months[ym][1]+=1
        histories.update(active)
        lagged.append((i,utc(i),utc(i-168),utc(i-1),prior,value,len(active),int(len(active)>=4),
                       *(int(s in active) for s in SYMBOLS)))
        if prepared is None:continue
        raw=next(prepared,None)
        check(raw is not None,"missing decision row",i)
        record=load(raw)
        check(len(record)==4 and record[0]==i and record[1]==value and len(record[2])==len(record[3])==7,"decision or lag",i)
        for s,v in zip(SYMBOLS,record[2]):
            check(record[3][SYMBOLS.index(s)] is cap15(feed,s,i),"separate threshold flag",s,i)
            expected=indicators(feed,s,i)
            if expected is None:
                check(v is None,"feature for invalid history",s,i)
                continue
            check(isinstance(v,list) and len(v)==15,"feature width",s,i)
            for k,(x,y) in enumerate(zip(v,expected)):
                check(type(x) in (float,int) and math.isfinite(x) and math.isclose(x,y,rel_tol=2e-12,abs_tol=2e-13),
                      "input disagrees with preceding bars",s,i,k,x,y)
    if prepared is not None:check(next(prepared,None) is None,"extra decision")
    n_full=sum(v[0] for v in months.values())
    n_good=sum(a*10>=b*7 for a,b in months.values())
    receipt=dict(rows={s:feed.state[s].count(b"V") for s in SYMBOLS},
                 dates=len(DECISIONS),full=n_full,eligible=n_good,months=months,complete_history=dict(histories),
                 index_days=sum(v is not None for v in mood.values()),coverage_pass=n_full*10>=len(DECISIONS)*7 and n_good>=18)
    return receipt,lagged


def runs(feed):
    gaps=[]
    for sym,states in feed.state.items():
        i=0
        while i<END:
            kind=states[i]
            j=i+1
            while j<END and states[j]==kind:j+=1
            if kind!=VALID:gaps.append((sym,utc(i),utc(j),j-i,CODE[kind]))
            i=j
    return gaps


def exposure_grid(feed,lagged):
    cells=Counter()
    for i,date,_,__,day,val,n,enough,*active in lagged:
        if not enough:continue
        month_end=BOUNDARIES[MONTHS.index(date[:7])+1]
        year_end=offset(str(int(date[:4])+1)+"-01")
        for sym,eligible in zip(SYMBOLS,active):
            if not eligible:continue
            for delay in (1,2):
                for length in DURATIONS:
                    kind,_=feed.exposure(sym,i,delay,length,END)
                    for label,finish in (("continuous",END),("calendar_year",year_end),("calendar_month",month_end)):
                        category="window_end" if i+delay+length>=finish else kind
                        cells[label,sym,delay,length,category]+=1
    return [(*k,n) for k,n in sorted(cells.items())]


def unavailable(item,amount):
    check(item["status"]=="unavailable" and item["http"]==404 and item["file"] in ("archive","checksum"),
          "unverified reason for absence")
    return (b"A" if item["file"]=="archive" else b"C")*amount


def inventory(manifest,base,freeze,reused,read=checked,clock_only=False):
    """Inspect exactly the declared artifacts. The reader is injectable for in-memory synthetic controls."""
    check(manifest["pin"]==PIN==reused["pin"] and manifest["start"]>=freeze["utc_ns"],"acquisition before amendment")
    check(reused["diagnostic"]==DIAGNOSTIC and len(reused["previous"])==9,"original batch identities")
    linkage=dict(reused["previous"])
    old=base.parent/"fresh"
    entries=manifest["files"]
    keys=[(m,s) for m in MONTHS for s in SYMBOLS]
    check([(r["month"],r["symbol"]) for r in entries]==keys,"fixed 168-entry roster")
    feed=Feed();log=[];omitted=[];clock={}
    prev=manifest["start"]
    base_reads=0
    for pos,item in enumerate(entries):
        ym,sym=keys[pos]
        name=filename(sym,ym)
        k=MONTHS.index(ym)
        f=base/"archive"/name
        count=BOUNDARIES[k+1]-BOUNDARIES[k]
        md=read(f.with_suffix(".zip.meta"),4096)
        check(load(md)==item,"source receipt disagreement",name)
        raw=ck=None
        source="new"
        if pos<9:
            source="original"
            reference=read(old/"archive"/(name+".meta"),4096)
            check(digest(reference)==item["original_meta_hash"]==linkage[name+".meta"],"saved metadata identity")
            prior=load(reference)
            check(all(prior[k]==v for k,v in item.items() if k not in ("original_meta_hash","meta")),"reused identities")
        elif pos==9:
            source="diagnostic"
            check((ym,sym)==("2018-02","BTCUSDT") and item["source"]=="diagnostic clock check" and
                  item["status"]=="verified","diagnostic reuse")
        else:
            check(prev<=item["start_ns"]<=item["end_ns"]<=manifest["end"],"nonserial archive receipt",name)
            prev=item["end_ns"]
            base_reads+=1 if item.get("file")=="checksum" else 2
        if item["status"]=="unavailable":
            flags=unavailable(item,count)
            feed.assign(sym,k,flags,None)
            availability=CODE[flags[0]]
            detail=dict(sha256="",hours=count,supplied="",kept=0,missing="",inactive="",partial="",
                        unaligned="",overlap="",inconsistent="")
        else:
            check(item["status"]=="verified" and "file" not in item,"status")
            availability="available"
            raw=read(f,250000)
            ck=read(f.with_suffix(".zip.CHECKSUM"),256)
            if source!="new":
                folder="archive" if pos<9 else "diagnosis"
                check(raw==read(old/folder/name,250000) and ck==read(old/folder/(name+".CHECKSUM"),256),"reused pair",name)
                if pos==9:check(digest(raw)==DIAGNOSTIC,"diagnostic checksum")
                else:check(digest(raw)==prior["meta"]["sha256"],"original checksum")
            flags,bars,detail,skipped=inspect_archive(sym,ym,raw,ck,clock,clock_only)
            if clock_only:
                declared=item["meta"]
                check(all(declared[key]==detail[key] for key in ("sha256","hours","supplied","unaligned","partial","overlap")),
                      "time counts or digest",name)
                check(detail["kept"]==declared["kept"]+declared["inactive"]+declared["inconsistent"]
                      and declared["missing"]==count-declared["kept"],"unaccounted hours",name)
            else:
                check(item["meta"]==detail,"source counts or digest",name,detail)
            omitted.extend(skipped)
            feed.assign(sym,k,flags,bars)
        if clock_only:
            detail={k:v for k,v in detail.items() if k not in ("inactive","inconsistent")}
            detail["full_clock_hours"]=detail.pop("kept")
            detail["without_full_clock"]=count-detail["full_clock_hours"]
            detail.pop("missing")
        log.append(dict(month=ym,symbol=sym,origin=source,availability=availability,
                        meta_sha256=digest(md),checksum_sha256=digest(ck) if ck else "",**detail))
    check(base_reads<=manifest["requests"]<=3*base_reads,"request totals outside policy")
    return feed,log,omitted


def confirm_prepared(feed,values,archive_hash,proof,prices,features):
    check(proof["pin"]==PIN and proof["archive"]==archive_hash,"prepared input pin")
    check(proof["binary"]==digest(prices) and prices==feed.price,"hourly bytes differ")
    check(proof["features"]==digest(features),"decision data changed")
    report,schedule=coverage(feed,values,BytesIO(features))
    check({k:proof[k] for k in report}==report,"prepared coverage mismatch")
    return report,schedule


def save_csv(folder,name,fields,rows):
    with (folder/name).open("w",encoding="ascii",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def publish_clock(folder,anchors,feed,log,skipped):
    folder.mkdir(exist_ok=True)
    save_csv(folder,"inventory.csv",list(log[0]),(r.values() for r in log))
    save_csv(folder,"clock_gaps.csv",["symbol","from","until_exclusive","hours","reason"],runs(feed))
    save_csv(folder,"omitted_clocks.csv",["symbol","month","open_ms","close_ms","reason"],skipped)
    anomalous=Counter((sym,ym) for sym,ym,t,end,_ in skipped if t%MS or end-t!=MS-1)
    hours=sum(r["full_clock_hours"] for r in log)
    gaps=sum(r["without_full_clock"] for r in log)
    check(hours+gaps==len(SYMBOLS)*END,"partition of clock hours")
    proof=dict(inputs=anchors,clock_only=True,prices_checked=False,activity_checked=False,returns_reviewed=False,
               availability=dict(Counter(r["availability"] for r in log)),full_clock_hours=hours,
               hours_without_full_clock=gaps,skipped_records=Counter(r[-1] for r in skipped),
               shifted_or_truncated_total=sum(anomalous.values()),btc_feb_2018_shifted_or_truncated=anomalous["BTCUSDT","2018-02"],
               outputs={p.name:digest(p.read_bytes()) for p in sorted(folder.glob("*.csv"))},
               source_code=digest(Path(__file__).read_bytes()))
    (folder/"receipt.json").write_text(json.dumps(proof,indent=2)+"\n",encoding="ascii",newline="\n")
    return proof


def account_windows(schedule,values):
    absent=sorted({r[4] for r in schedule if r[5] is None})
    unique={row[4] for row in schedule}
    return dict(required_prior_dates=len(unique),missing_or_ambiguous=absent,
                ambiguous=sorted(day for day,v in values.items() if v is None and day in unique),
                available_review_times=sum(r[5] is not None for r in schedule),
                missing_review_times=sum(r[5] is None for r in schedule),
                missing_with_four_histories=sum(r[5] is None and r[7] for r in schedule),
                source="Alternative.me Crypto Fear & Greed Index",
                source_url="https://alternative.me/crypto/fear-and-greed-index/",
                original_publication_or_revision_time_verified=False)


def publish(folder,anchors,feed,log,skipped,report,schedule,values):
    folder.mkdir(exist_ok=True)
    save_csv(folder,"inventory.csv",list(log[0]),(row.values() for row in log))
    save_csv(folder,"unavailable.csv",["symbol","from","until_exclusive","hours","reason"],runs(feed))
    save_csv(folder,"omitted_records.csv",["symbol","month","open_ms","close_ms","reason"],skipped)
    save_csv(folder,"decisions.csv",["hour","decision_utc","history_first_open","history_last_open",
             "prior_utc_date","previous_index","eligible_assets","four_histories",*SYMBOLS],schedule)
    save_csv(folder,"coverage.csv",["month","eligible_times","all_times","at_least_70pct"],
             ((ym,n,k,int(10*n>=7*k)) for ym,(n,k) in report["months"].items()))
    baseline=list(btc_intervals(feed))
    save_csv(folder,"bitcoin.csv",["span","entry_delay","entry_utc","exit_utc","both_endpoints",
             "all_prices","unavailable_hours","first_gap"],baseline)
    save_csv(folder,"intervals.csv",["window","symbol","delay_hours","max_hold_hours","kind","opportunities"],
             exposure_grid(feed,schedule))
    states={sym:{kind:feed.state[sym].count(key) for key,kind in CODE.items()} for sym in SYMBOLS}
    check(all(sum(q.values())==END for q in states.values()),"hourly coverage partition")
    proof=dict(inputs=anchors,coverage=report,states=states,availability=dict(Counter(r["availability"] for r in log)),
               threshold_70pct=10*report["full"]>=7*len(schedule),threshold_18months=report["eligible"]>=18,
               mood=account_windows(schedule,values),bitcoin_whole_period=baseline[:2],
               skipped_records=Counter(t[-1] for t in skipped),
               outputs={p.name:digest(p.read_bytes()) for p in sorted(folder.glob("*.csv"))},
               source_code=digest(Path(__file__).read_bytes()),returns_reviewed=False)
    (folder/"receipt.json").write_text(json.dumps(proof,indent=2)+"\n",encoding="ascii",newline="\n")
    return proof


def run(archive_hash,prepared_hash,clock_only=False):
    freeze=sealed()
    check(not (FRESH/"PAUSED.json").exists(),"ingestion paused")
    check(all(re.fullmatch("[0-9a-f]{64}",v) for v in (archive_hash,prepared_hash) if v is not None),"digest format")
    if prepared_hash:
        raw=checked(FRESH/"Prepared.json",200000)
        check(digest(raw)==prepared_hash,"prepared digest")
        proof=load(raw)
        if archive_hash:check(proof["archive"]==archive_hash,"archive link")
        archive_hash=proof["archive"]
    raw=checked(FRESH/"Archives.json",400000)
    check(digest(raw)==archive_hash,"completed manifest digest")
    manifest=load(raw)
    reuse=checked(FRESH/"Reuse.json",10000)
    feed,log,omissions=inventory(manifest,FRESH,freeze,load(reuse),clock_only=clock_only)
    if clock_only:
        anchors=dict(original=ORIGINAL,amendment=PIN,inventory=archive_hash,reuse=digest(reuse))
        result=publish_clock(HERE/"clock",anchors,feed,log,omissions)
        print("Clock only",result["availability"],result["full_clock_hours"],result["skipped_records"])
        return
    snapshot=checked(LAB/"teams"/"mood"/"alternative-me-fng.json",500000)
    check(digest(snapshot)==INDEX,"index source mismatch")
    values=observations(snapshot)
    if prepared_hash:
        report,schedule=confirm_prepared(feed,values,archive_hash,proof,checked(FRESH/"hours.bin",8000000),
                                        checked(FRESH/"available.jsonl",14000000))
    else:
        report,schedule=coverage(feed,values)
    anchors=dict(original=ORIGINAL,amendment=PIN,inventory=archive_hash,prepared=prepared_hash,
                 index=INDEX,reuse=digest(reuse),independent_binary=digest(feed.price))
    folder=HERE/("prepared" if prepared_hash else "archives")
    result=publish(folder,anchors,feed,log,omissions,report,schedule,values)
    print("Data-only review",folder.name,result["availability"],report["full"],report["eligible"],report["coverage_pass"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives",help="SHA-256 of final Archives.json")
    parser.add_argument("--prepared",help="SHA-256 of final Prepared.json")
    parser.add_argument("--clock-only",action="store_true",help="Only inspect archive identities and UTC boundaries")
    opts=parser.parse_args()
    if not (opts.archives or opts.prepared):parser.error("A finalized input digest is required")
    if opts.clock_only and opts.prepared:parser.error("Use --archives with --clock-only")
    run(opts.archives,opts.prepared,opts.clock_only)
