"""PIP-197 critic. Independently verify time, original calendar, and price files."""
from datetime import datetime, UTC
from pathlib import Path
import csv
import hashlib
import io
import json
import math
import struct
import sys
import zipfile

HERE=Path(__file__).resolve().parent
LEAD=HERE.parent
LAB=HERE.parents[2]
RATES={"free":(0,0),"lower":(1000,310),"standard":(2000,3100),"higher":(5000,6200)}
CASES={"small":(8000000,620000,820000),"idle":(40000000000,620000,820000),
       "scaled":(40000000000,3100000000,4100000000)}
WINDOWS={"validation":["2025-08","2025-09","2025-10","2025-11","2025-12","2026-01"],
         "later":["2026-02","2026-03","2026-04","2026-05","2026-06","2026-07"]}
PRICE=LAB/"teams/price_room"
STABILITY=LAB/"teams/adaptive_stability"
HOUR=3600


def require(condition,reason):
    if not condition:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(path,pin=None):
    require(path.is_file() and not path.is_symlink(),"missing "+path.name)
    body=path.read_bytes()
    require(pin is None or digest(body)==pin,"digest "+path.name)
    return body


def csv_rows(path):
    return list(csv.DictReader(io.StringIO(read(path).decode("utf-8-sig"))))


def save(name,obj):
    blob=(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False,ensure_ascii=True)+"\n").encode("ascii")
    dest=HERE/name
    require(dest.parent==HERE and dest.resolve()==dest,"output path")
    if not dest.exists():
        with dest.open("xb") as out:
            out.write(blob)
    require(read(dest)==blob,"output mismatch "+name)
    return digest(blob)


def stamp(month):
    return int(datetime.fromisoformat(month+"-01").replace(tzinfo=UTC).timestamp())


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m")


def pre(principal,q,r):
    require(type(principal) is int and principal>0 and type(q) is int and 0<=q<=1000000 and
            type(r) is float and math.isfinite(r) and r>0,"invalid pricing")
    return math.floor(principal*((1000000-q)/1000000)**2*r)-principal


def verify_prior():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.float_info.mant_dig==53 and __debug__,"Python 3.12 -B -I -S")
    fee=json.loads(read(PRICE/"Receipt.json","e041c510f7eeb395db85f1c90c2751820665209e24f14addac60c2632c8822b6"))
    for name,pin in fee["sha256"].items():
        read(PRICE/name,pin)
    fee_inputs=json.loads(read(PRICE/"Freeze.json",fee["freeze"]))
    for name in ("inputs/majors.bin","inputs/majors.json","protocol.json","run01/arm-11.json",
                 "run01/receipt.json","teams/skip_ceiling/Bounds.json","Study.md"):
        read(LAB/name,fee_inputs["lab"][name])
    older=json.loads(read(STABILITY/"Agreement.json","cb02ca379e8e789606112a44c70d0dc21bb2d4d5dff5898bd4dcd1362c114e53"))
    for file in ("Matched.csv","Monthly.csv","Results.json"):
        read(STABILITY/file,older["pins"][file])
    meta=json.loads(read(LAB/"inputs/majors.json"))
    read(LAB.parent/"pip-leap/architecture/manifest.json",meta["source"])
    proto=json.loads(read(LAB/"protocol.json"))["data"]
    require(proto["hours"][10]==24 and proto["arms"][10]=="Adaptive mix" and
            proto["sources"]["majors"]["bin"]==meta["sha"],"wrong rule")


def raw():
    meta=json.loads(read(LAB/"inputs/majors.json"))
    tape=read(LAB/"inputs/majors.bin",meta["sha"])
    archives=LAB.parent/"pip-leap/architecture"
    index=json.loads(read(archives/"manifest.json",meta["source"]))["sources"]
    monthly={(x["symbol"],x["month"]):x for x in index}
    require(len(monthly)==len(index)==175 and len(meta["symbols"])==7,"archive index")
    all_months=WINDOWS["validation"]+WINDOWS["later"]+["2026-08"]
    by_name={}
    bar=struct.Struct("<7d")
    files=0
    for i,symbol in enumerate(meta["symbols"]):
        base=archives/"archive" if symbol!="BTCUSDT" else LAB.parent/"pip-eight-evidence/macro-archive"
        history={}
        for label,next_label in zip(all_months,all_months[1:]):
            item=monthly[symbol,label]
            filename=f"{symbol}-1h-{label}.zip"
            require(filename==item["file"] and not item["inactive"],"metadata gap")
            require(read(base/(filename+".CHECKSUM")).decode("ascii").split()==[item["sha256"],filename],
                    "sidecar disagreement")
            with zipfile.ZipFile(io.BytesIO(read(base/filename,item["sha256"]))) as archive:
                member=filename[:-4]+".csv"
                require(archive.namelist()==[member] and archive.getinfo(member).file_size<=350000,"bad zip")
                rows=csv.reader(io.StringIO(archive.read(member).decode("ascii")))
                for t,r in zip(range(stamp(label),stamp(next_label),HOUR),rows,strict=True):
                    require(len(r)==12 and int(r[0])==1000000*t and int(r[6])==1000000*(t+HOUR)-1,"timestamp")
                    parsed=tuple(float(r[j]) for j in (1,2,3,4,7,8,10))
                    op,hi,lo,cl,vol,trades,buy=parsed
                    require(all(math.isfinite(x) for x in parsed) and 0<lo<=min(op,cl)<=max(op,cl)<=hi and
                            vol>0 and 0<=buy<=vol and trades>0 and trades.is_integer(),"bar validity")
                    k=i*meta["hours"]+(t-meta["start"])//HOUR
                    require(tape[k*bar.size:(k+1)*bar.size]==bar.pack(*parsed),"raw archive discrepancy")
                    history[t]=(op,lo)
            files+=1
        by_name[symbol]=history
    return by_name,dict(files=files,priced_hours=sum(map(len,by_name.values())),symbols=len(by_name),
                         start=stamp(all_months[0]),exclusive_end=stamp(all_months[-1]))


def first_close(d,history):
    """Inspect each held hour once and ignore the timed sale hour's low."""
    get=lambda h:history.get(d+(h+1)*HOUR)
    require(get(0) is not None,"missing entry")
    basis=get(0)[0]
    for j in range(25):
        observation=get(j)
        require(observation is not None,"missing held price")
        op,lo=observation
        require(math.isfinite(op) and math.isfinite(lo) and 0<lo<=op,"malformed price")
        t=d+(j+1)*HOUR
        if j==24:
            return t,"time",op/basis
        if lo<=.85*basis:
            return t,"stop",min(op/basis,.85)
    raise AssertionError("holding past expiry")


def passive(left,right,sol):
    hours=range(left+HOUR,right,HOUR)
    require(len(hours)>1 and all(t in sol and sol[t] and math.isfinite(sol[t][0]) and sol[t][0]>0
                                 for t in hours),"missing SOL price")
    return sol[hours[-1]][0]/sol[hours[0]][0]


def dates_and_prices():
    markets,quality=raw()
    arm=json.loads(read(LAB/"run01/arm-11.json"))["books"]["majors"]
    require(arm["id"]==11 and arm["duration"]==24,"arm identity")
    bounds=json.loads(read(LAB/"teams/skip_ceiling/Bounds.json"))
    previous=csv_rows(PRICE/"Sales.csv")
    matched=csv_rows(STABILITY/"Matched.csv")
    periods={}
    for w,months in WINDOWS.items():
        key="majors|11|"+w
        left=stamp(months[0])
        right=stamp("2026-02" if w=="validation" else "2026-08")
        base={v["scenario"]:v for v in arm["outcomes"] if v["phase"]==w}
        records=[r for r in previous if r["key"]==key]
        independent=[r for r in matched if r["key"]==key]
        require(len(records)==len(independent)==len(bounds[key]["rows"])==124 and
                bounds[key]["status"]=="COMPLETE","input count")
        for rate in ("standard","lower"):
            require(len(base[rate]["trades"])==124 and base[rate]["unresolved"] is None,"original missing trade")
        settlements={"standard":8000000,"lower":8000000}
        previous_sale=left-1
        sales=[]
        for i,row in enumerate(records):
            d,s=int(row["decision"]),row["symbol"]
            require(s in markets and d%(6*HOUR)==0 and left<=d and d+25*HOUR<right and
                    d>previous_sale,"calendar timing")
            sold,why,ratio=first_close(d,markets[s])
            entry=d+HOUR
            history=markets[s]
            require((int(row["entry"]),int(row["principal"]),int(row["sale"]),row["reason"])==
                    (entry,620000,sold,why),"entry or exit mismatch")
            require(row["entry_hex"]==history[entry][0].hex() and row["sale_open_hex"]==history[sold][0].hex()
                    and row["sale_low_hex"]==history[sold][1].hex() and row["ratio_hex"]==ratio.hex(),
                    "price mismatch")
            require(independent[i]["ratio_hex"]==row["ratio_hex"] and int(independent[i]["sale"])==sold
                    and int(independent[i]["decision"])==d and independent[i]["symbol"]==s,"PIP-191 timing")
            changes={}
            for rate,(q,fee) in RATES.items():
                amount=pre(620000,q,ratio)
                require(amount==int(row["base_"+str(q//100)]),"PIP-190 amount")
                net=amount-2*fee
                if rate in settlements:
                    require(620000+2*fee<=min(settlements[rate]//10,820000),"prior affordability")
                    settlements[rate]+=net
                    require(base[rate]["trades"][i]==[d,s,entry,sold,why,620000,round(ratio,12),net,settlements[rate]]
                            and int(independent[i][rate])==net and int(independent[i][rate+"_balance"])==settlements[rate],
                            "previous ledger")
                changes[rate]=net
            require(bounds[key]["rows"][i]==[d,s,620000,why,sold,changes["standard"],changes["higher"]],
                    "PIP-187 mismatch")
            sales.append(dict(decision=d,symbol=s,entry=entry,sale=sold,reason=why,ratio_hex=ratio.hex(),
                              buy_month=month(entry),sale_month=month(sold)))
            previous_sale=sold
        sol=passive(left,right,markets["SOLUSDT"])
        for rate,(q,f) in RATES.items():
            if rate in base:
                require(base[rate]["hold_sol"]==pre(620000,q,sol)-2*f,"SOL control mismatch")
        periods[w]=dict(sales=sales,sol_ratio_hex=sol.hex(),stops=sum(x["reason"]=="stop" for x in sales),
                        cross_month=sum(x["buy_month"]!=x["sale_month"] for x in sales))
    return dict(raw=quality,periods=periods)
