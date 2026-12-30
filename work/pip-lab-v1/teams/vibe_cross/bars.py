"""Independent parsing of official spot OHLC files. No external calls or packages."""
import calendar
import csv
import datetime as dt
from decimal import Decimal
from io import BytesIO, StringIO
import json
import re
import zipfile
from collect import ROOT, OLD, CACHE, MONTHS, save, verify, sha, check

FREEZE="a9ff203977d3eb14a8068dba4d68cdb5bd9a4e8e92ca5443d0726f1a914dce28"


def table(columns, rows):
    out=StringIO(newline="")
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def unpack(folder, month, interval, expected):
    name=f"BTCUSDT-{interval}-{month}.zip"
    archive=folder/name
    proof=folder/(name+".CHECKSUM")
    check(archive.resolve()==archive and proof.resolve()==proof)
    check(60<archive.stat().st_size<250000 and 65<proof.stat().st_size<256)
    data=archive.read_bytes()
    signature=proof.read_bytes()
    check([sha(data),sha(signature)]==expected and
          signature.decode("ascii").split()==[sha(data),name],"invalid checksum "+name)
    with zipfile.ZipFile(BytesIO(data)) as z:
        check(len(z.infolist())==1,"single member "+name)
        item=z.infolist()[0]
        check(item.filename==item.orig_filename==name[:-4]+".csv" and
              0<item.file_size<=350000 and not item.flag_bits&1,"member "+name)
        raw=z.read(item)
        check(len(raw)==item.file_size,"member length "+name)
    rows=list(csv.reader(StringIO(raw.decode('ascii'),newline=''),strict=True))
    y,m=map(int,month.split("-"))
    nd=calendar.monthrange(y,m)[1]
    step=1 if interval=="1d" else 24
    check(len(rows)==nd*step,"missing observations "+name)
    unit=1000 if y<2025 else 1_000_000
    begin=calendar.timegm((y,m,1,0,0,0))*unit
    stride=86400*unit//step
    obs=[]
    for i,q in enumerate(rows):
        check(len(q)==12 and all(re.fullmatch(r"[0-9]{1,20}(?:[.][0-9]{1,24})?",s)
              for s in q),"fields "+name)
        check(int(q[0])==begin+stride*i and int(q[6])==begin+stride*(i+1)-1,
              "bad clock "+name)
        o,h,l,c,v,turnover,taker,bought=(Decimal(q[k]) for k in (1,2,3,4,5,7,9,10))
        check(0<l<=min(o,c)<=max(o,c)<=h and v>0 and turnover>0 and int(q[8])>0,
              "OHLC or activity "+name)
        check(taker<=v and bought<=turnover and bool(taker)==bool(bought),"volume "+name)
        check(l*v*Decimal(".999")<=turnover<=h*v*Decimal("1.001"),"turnover "+name)
        obs.append((o,h,l,c))
    days=[]
    for d in range(nd):
        seq=obs[step*d:step*(d+1)]
        days.append((dt.date(y,m,d+1),seq[0][0],max(r[1] for r in seq),
                     min(r[2] for r in seq),seq[-1][3]))
    return days,dict(archive=name,sha256=sha(data),proof=sha(signature),
                     csv_sha256=sha(raw),rows=len(rows),time_unit=unit)


def read_prices():
    fixed=verify(FREEZE)
    packet=(ROOT/"Collection.json").read_bytes()
    files=json.loads(packet)
    check(files["freeze"]==FREEZE and set(files["daily"])<=set(MONTHS))
    check(files["fallback"]==[m for m in MONTHS if m not in files["daily"]])
    check(bool(files["fallback"])==bool(files["issue"]))
    inputs=[]
    days=[]
    matched=0
    for month in MONTHS:
        reference,hourly=unpack(OLD,month,"1h",fixed["hourly"][month])
        if month in files["daily"]:
            rows,daily=unpack(CACHE,month,"1d",files["daily"][month])
            check(reference==rows,"OHLC mismatch "+month)
            matched+=len(rows)
        else:
            rows,daily=reference,None
        inputs.append(dict(month=month,daily=daily,hourly=hourly))
        days.extend(rows)
    left=dt.date(2023,11,1)
    right=dt.date(2026,12,1)
    check(len(days)==(right-left).days==1126)
    check(all((row[0]-left).days==i for i,row in enumerate(days)))
    return days,dict(freeze=FREEZE,collection=sha(packet),files=inputs,
                     days=len(days),hours=len(days)*24,paired_daily=matched,
                     hourly_only=files["fallback"],missing_days=0)
