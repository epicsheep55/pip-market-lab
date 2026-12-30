"""Monthly trend input audit only. No holdings, outcomes, signals from a service or account."""
from collections import Counter
from datetime import datetime,timezone
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile
import csv,json

HERE=Path(__file__).resolve().parent
WORK=HERE.parents[1]
PRE=WORK/"pip-eight-evidence"
SOL5=PRE/"candles/history"
BTC=PRE/"macro-archive"
SOL1=HERE.parent/"architecture/archive"

def offset(n):
    x=2020*12+11+n
    return x//12,x%12+1
def boundary(n):
    return int(datetime(*offset(n),1,tzinfo=timezone.utc).timestamp())
def text_month(n):
    y,m=offset(n)
    return f"{y:04d}-{m:02d}"

def ending_close(asset,n):
    """Inspect only the final completed hour of each source archive."""
    y,m=offset(n)
    old=asset=="SOL" and (y,m)<(2024,7)
    span="5m" if old else "1h"
    folder=SOL5 if old else SOL1 if asset=="SOL" else BTC
    name=f"{asset}USDT-{span}-{y}-{m:02}"
    data=(folder/(name+".zip")).read_bytes()
    h,identity=(folder/(name+".zip.CHECKSUM")).read_text("ascii").strip().split()
    assert identity.lstrip("*")==name+".zip" and h.lower()==sha256(data).hexdigest()
    with ZipFile(BytesIO(data)) as z:
        assert z.namelist()==[name+".csv"]
        tail=z.read(name+".csv").rstrip().rsplit(b"\n",13)
    scale=1000000 if y>=2025 else 1000
    width=300 if old else 3600
    rows=tail[-(3600//width):]
    end=boundary(n+1)
    for j,b in enumerate(rows):
        x=b.split(b",")
        t=end-3600+width*j
        if len(x)!=12 or int(x[0])!=t*scale or int(x[6])!=(t+width)*scale-1:
            return None
        if int(x[8])<=0 or min(Decimal(x[5].decode()),Decimal(x[7].decode()))<=0:
            return None
        o,high,low,c=[Q(k.decode()) for k in x[1:5]]
        if not(0<low<=c<=high and low<=o<=high):return None
    return c
def compare(now,old,band=0):
    if now is None or old is None:return None
    answer=now>old
    assert now>0 and old>0
    if band and ((now*(10000-band)>old*(10000+band)) != (now*(10000+band)>old*(10000-band))):
        return "sensitive"
    return answer
def combined(a,b):
    if a is None or b is None:return None
    return a and b
def runs(values,desired=True):
    output=[]
    for i,x in enumerate(values):
        if x is not desired:continue
        if i and values[i-1] is desired:output[-1]+=1
        else:output.append(1)
    return output
def non_overlapping(positions,width):
    end=None
    n=0
    for t in positions:
        if end is None or t-width>=end:
            n+=1
            end=t
    return n
def features(n,sol,btc):
    a=compare(sol[n-1],sol[n-13])
    b=compare(btc[n-1],btc[n-13])
    c=compare(sol[n-1],sol[n-7])
    scores={"annual":a,"bitcoin":b,"both":combined(a,b),"six":c}
    sensitive={f"sensitive_{band}_{name}":compare(values[n-1],values[n-1-width],band)=="sensitive"
        for name,values,width in [("annual",sol,12),("bitcoin",btc,12),("six",sol,6)] for band in (10,50)}
    return {"start_utc":text_month(n),"last_known_month":text_month(n-1),"annual_baseline_month":text_month(n-13),
           "six_baseline_month":text_month(n-7),**scores,**sensitive}

def summarize(rows):
    names=("annual","bitcoin","both","six")
    result={}
    for name in names:
        seq=[r[name] for r in rows]
        n=12 if name!="six" else 6
        true=[i for i,x in enumerate(seq) if x is True]
        observed=[i for i,x in enumerate(seq) if x is not None]
        result[name]={"known":len(observed),"positive_target":len(true),
            "target_streaks":runs(seq),"negative_streaks":runs(seq,False),
            "nonoverlapping_inputs_max":non_overlapping(observed,n),
            "nonoverlapping_positive_inputs_max":non_overlapping(true,n),
            "known_target_changes":sum(u!=v for u,v in zip(seq,seq[1:]) if u is not None and v is not None)}
    gaps={}
    for a,b in combinations(names,2):
        arms=Counter((r[a],r[b]) for r in rows if None not in (r[a],r[b]))
        gaps[f"{a}_vs_{b}"]={"cross_counts":{f"{int(x)}{int(y)}":arms[x,y] for x in (False,True) for y in (False,True)},
            "discordant_months":[r["start_utc"] for r in rows if None not in (r[a],r[b]) and r[a]!=r[b]]}
    return {"targets":result,"contrasts":gaps,
            "uncertain_targets":{k:sum(bool(r[k]) for r in rows) for k in rows[0] if k.startswith("sensitive_")}}
def tests():
    assert compare(5,5)==False and compare(4,3) and not compare(3,4)
    assert compare(1001,1000,10)=="sensitive" and compare(1100,1000,10)==True
    assert runs([None,True,True,None,True,False,True,True])==[2,1,2]
    assert non_overlapping(range(59),12)==5 and non_overlapping(range(59),6)==10
    values=list(range(1,73))
    assert all(features(13,values,values)[k] for k in ("annual","bitcoin","both","six"))
    later=[v if i<13 else 1 for i,v in enumerate(values)]
    assert features(13,values,values)==features(13,later,later)
    assert not features(14,later,later)["both"]
    assert text_month(13)=="2022-01" and text_month(71)=="2026-11"

def main():
    tests()
    sol=[ending_close("SOL",i) for i in range(71)]
    btc=[ending_close("BTC",i) for i in range(71)]
    rows=[features(n,sol,btc) for n in range(13,72)]
    assert len(rows)==59
    with (HERE/"monthly-support.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    stats=summarize(rows)
    stats["scope"]="Only completed prior month-end close inputs. No trading path, forecast skill, independence or live eligibility inferred."
    stats["missing_month_ends"]={s:[text_month(i) for i,p in enumerate(v) if p is None] for s,v in [("SOL",sol),("BTC",btc)]}
    (HERE/"monthly-support.json").write_text(json.dumps(stats,indent=2)+"\n",encoding="utf-8")
    print(stats["targets"])
    print(stats["contrasts"]["annual_vs_bitcoin"],stats["uncertain_targets"])
if __name__=="__main__":main()
