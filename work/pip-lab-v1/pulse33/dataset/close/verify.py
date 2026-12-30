"""Recompute only from the saved application screens and two same-day raw directories."""
from pathlib import Path
from fractions import Fraction as F
from hashlib import sha256
import json,re

ROOT=Path(__file__).resolve().parent
APP=ROOT.parents[1]/"operator/paper"
US=ROOT.parents[2]/"world33/dataset/first/inputs"
SIDES=("gainers","losers")
OLD="31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747"
NEW="e62f685eb230e9b899d02e75ca292ce566c3ee086edeea48d52f709e659da23e"
NAS="8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948"
SEC="e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33"

def need(x):
    if not x:
        raise ValueError("frozen close mismatch")

def read(path,pin):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==pin)
    return raw

def class_of(description):
    suffix=description.rsplit(" - ",1)[-1].strip()
    return {"American Depositary Shares":"ADS","Ordinary Shares":"ordinary","Class A Ordinary Shares":"ordinary",
            "Common Stock":"common","Class A Common Stock":"common","Warrant":"warrant",
            "Warrants":"warrant","Rights":"right","Contingent Value Rights":"right"}[suffix]

def inspect(snapshot,directory,sec):
    seen=set()
    out={}
    for side,sign in zip(SIDES,(1,-1)):
        prior=None
        records=[]
        for pos,row in enumerate(snapshot[side],1):
            symbol=row["symbol"]
            need(symbol not in seen)
            seen.add(symbol)
            magnitude=F(row["percent_change"])*sign
            need(F(row["price"])>0 and magnitude>0 and (prior is None or prior>magnitude))
            prior=magnitude
            desc=None
            lineno=None
            status=None
            if symbol in directory:
                lineno,fields=directory[symbol]
                desc=fields[1]
                status=fields[4]
                need(fields[3]==fields[6]==fields[7]=="N" and status in ("N","D"))
                kind=class_of(desc)
            else:
                need(symbol in ("NE.WS","FLYX.WS","CLBR.WS"))
                root=symbol[:-3]
                observed={r[2]:r[0] for r in sec if r[2] in (root,root+"-WT",root+"-WTA",symbol) and r[3]=="NYSE"}
                need(symbol not in observed and observed[root]==observed[root+"-WT"])
                if root=="NE":
                    need(observed["NE-WTA"]==observed["NE"]==1895262)
                kind="warrant form, exact class unverified"
            records.append(dict(**row,position=pos,kind=kind,status=status,name=desc,source_line=lineno))
        included=[x for x in records if x["kind"] in ("common","ordinary","ADS")][:5]
        need(len(included)==5)
        bound=included[-1]["position"]
        excluded=[{k:r[k] for k in ("kind","position","symbol")} for r in records[:bound] if r not in included]
        out[side]=dict(first_five=included,prefix=bound,excluded=excluded)
    return out

def ratio(first,second):
    value=(F(second["price"])/F(first["price"])-1)*100
    scaled=round(value*100)
    return ("-" if scaled<0 else "")+f"{abs(scaled)//100}.{abs(scaled)%100:02d}"

def reference_range(row):
    pct=100+F(row["percent_change"])
    need(pct>F(1,200))
    return tuple(F(row["price"])*100/(pct+d) for d in (F(1,200),-F(1,200)))

def verify():
    n=read(US/"nasdaq.txt",NAS).decode().splitlines()
    directory={row[0]:(i,row) for i,x in enumerate(n[1:-1],2) if (row:=x.split("|"))}
    need(len(directory)==len(n)-2)
    sec=json.loads(read(US/"sec.json",SEC))["data"]
    a=json.loads(read(APP/"AppMovers.json",OLD))
    b=json.loads(read(APP/"close/Movers.json",NEW))
    need(a["asof_utc"]=="2026-12-30T17:34:00.124086438Z" and b["asof_utc"]=="2026-12-30T21:02:00.137146817Z")
    need(all(q["market"]=="stocks" and q["orders"]==0 and q["research_only"] is True for q in (a,b)))
    panels={"before":inspect(a,directory,sec),"post":inspect(b,directory,sec)}
    raw=(APP/"close/Ranks.json").read_bytes()
    ranks=json.loads(raw)
    need(ranks["intraday_hash"]==OLD and ranks["main_hash"]==NEW)
    for key,screen in (("before",a),("post",b)):
        need(ranks[key]["asof_utc"]==screen["asof_utc"])
        for side in SIDES:
            for name,value in panels[key][side].items():
                need(ranks[key][side][name]==value)
    names=lambda key:{r["symbol"]:r for side in SIDES for r in panels[key][side]["first_five"]}
    old,late=names("before"),names("post")
    need(old.keys()-late.keys()=={"NWGL","FFAI"} and late.keys()-old.keys()=={"FLL","SXTC"})
    common=old.keys()&late.keys()
    need(len(common)==8 and set(ranks["shared_leaders"])==common)
    ratios={}
    for sym in sorted(common):
        x,y=old[sym],late[sym]
        r=ratio(x,y)
        need(ranks["shared_leaders"][sym]==dict(change_between_quotes_pct=r,intraday_price=x["price"],later_price=y["price"]))
        ab,cd=reference_range(x),reference_range(y)
        need(max(ab[0],cd[0])<=min(ab[1],cd[1]))
        ratios[sym]=r
    need([s for s,x in late.items() if x["status"]=="D"]==["DFLI","INTZ","FLL"])
    need([s for s,x in late.items() if x["kind"]=="ADS"]==["LXEH"])
    return dict(ranks_sha256=sha256(raw).hexdigest(),market_calls=0,orders=0,
                leaders={side:[r["symbol"] for r in panels["post"][side]["first_five"]] for side in SIDES},
                ratio_changes_percent=ratios,prior_ranges_overlap=8,alias_holds=["NE.WS"])

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
