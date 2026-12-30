"""Read-only independent monthly archive validation. Never contacts a provider."""
from engine import Bar, SYMS, RULES, make_signals, run
from decimal import Decimal
from datetime import datetime, timezone
from calendar import monthrange
from pathlib import Path
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO,TextIOWrapper
from zipfile import ZipFile, ZIP_DEFLATED
import argparse,csv,json

HERE=Path(__file__).resolve().parent
ARCH=HERE.parents[1]/"architecture"
BTC=HERE.parents[2]/"pip-eight-evidence"/"macro-archive"
def month(number):
    y=2024+(6+number)//12
    m=1+(6+number)%12
    return y,m
def decode(blob,name,year,m):
    first=int(datetime(year,m,1,tzinfo=timezone.utc).timestamp())
    hours=24*monthrange(year,m)[1]
    scale=1_000_000 if year>=2025 else 1_000
    rows=[]
    with ZipFile(BytesIO(blob)) as z:
        if z.namelist()!=[name+".csv"]:raise ValueError("Archive member identity")
        with TextIOWrapper(z.open(name+".csv"),encoding="ascii",newline="") as f:
            for j,r in enumerate(csv.reader(f)):
                t=first+3600*j
                if len(r)!=12 or int(r[0])!=t*scale or int(r[6])!=(t+3600)*scale-1:
                    raise ValueError(f"Bad {name} row {j} grid")
                prices=[Decimal(r[k])*100_000_000 for k in range(1,5)]
                if not all(x.is_finite() and int(x)==x and x>0 for x in prices):
                    raise ValueError("Price bounds/precision")
                o,h,l,c=map(int,prices)
                if not(l<=o<=h and l<=c<=h):
                    raise ValueError("OHLC inconsistency")
                if int(r[8])<=0 or not all(Decimal(r[k]).is_finite() and Decimal(r[k])>0 for k in (5,7)):
                    raise ValueError("Inactive or absent activity")
                rows.append(Bar(t,o,h,l,c))
    if len(rows)!=hours:raise ValueError(f"Short archive {name}")
    return rows

def self_test():
    for y in (2024,2025):
        val=1000 if y==2024 else 1000000
        j0=int(datetime(y,1,1,tzinfo=timezone.utc).timestamp())
        name=f"BTCUSDT-1h-{y}-01"
        rows="".join(f"{t*val},100,110,98,101,10,{(t+3600)*val-1},1000,5,2,200,0\n" for t in range(j0,j0+744*3600,3600))
        def wrap(s):
            blob=BytesIO()
            with ZipFile(blob,"w",ZIP_DEFLATED) as z:z.writestr(name+".csv",s)
            return blob.getvalue()
        assert len(decode(wrap(rows),name,y,1))==744
        for case in (rows.replace("110","99",1),rows.replace(",5,",",0,",1),rows[:rows.rindex("\n",-150,-5)+1]):
            try:decode(wrap(case),name,y,1)
            except ValueError:pass
            else:raise AssertionError("Accepted malformed archive")
    print("Synthetic monthly ZIP checks passed")

def load():
    manifest=json.loads((ARCH/"manifest.json").read_text(encoding="utf-8-sig"))
    checks=manifest["missing_or_inactive"]
    registry={x["file"]:x for x in manifest["sources"]}
    if checks!={a:[] for a in SYMS} or len(registry)!=175 or manifest["hourly_bars"]!=127848:
        raise ValueError("Independent archive release criteria unmet")
    books={s:[] for s in SYMS}
    hashes={}
    for sym in SYMS:
        folder=BTC if sym=="BTC" else ARCH/"archive"
        for n_month in range(25):
            y,m=month(n_month)
            name=f"{sym}USDT-1h-{y}-{m:02}"
            blob=(folder/(name+".zip")).read_bytes()
            expected,reported=(folder/(name+".zip.CHECKSUM")).read_text(encoding="ascii").strip().split()
            actual=sha256(blob).hexdigest()
            item=registry[name+".zip"]
            if (item["sha256"]!=actual or item["hours"]!=item["bars"] or item["inactive"]
                    or expected.lower()!=actual or reported.lstrip("*")!=name+".zip"):
                raise ValueError("Digest or sidecar filename mismatch "+name)
            hashes[name]=actual
            books[sym].extend(decode(blob,name,y,m))
    return books,hashes

def compute():
    books,hashes=load()
    s,e=744,744+730*24
    assert all(len(x)==e for x in books.values())
    q=make_signals(books,s,e)
    results,ledger,days=[],[],{}
    for rule in RULES:
        variants={"primary":{"full":True},"zero":{"bps":0},"light":{"bps":10},
            "heavy":{"bps":50},"no_extra_delay":{"lag":0},"all_stops":{"stop_all":True},"stress":{"stress":True}}
        for name,options in variants.items():
            result,rows,curve=run(books,q,s,e,rule,**options)
            result["case"]=name
            results.append(result)
            if name=="primary":
                print(rule,result,flush=True)
                ledger.extend([dict(rule=rule,**asdict(t)) for t in rows])
                days[rule]=curve[23::24]
    proof={"assumptions":"Integer millionths USD. Index 744 starts test. No real fills.","archive_hashes":hashes,
           "bars":sum(len(t) for t in books.values()),"results":results,"daily_marks":days}
    (HERE/"computed.json").write_text(json.dumps(proof,indent=2)+"\n",encoding="utf-8")
    with (HERE/"primary.csv").open("w",newline="",encoding="ascii") as f:
        w=csv.DictWriter(f,fieldnames=ledger[0])
        w.writeheader()
        w.writerows(ledger)

if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--released",action="store_true")
    self_test()
    if args.parse_args().released:compute()
