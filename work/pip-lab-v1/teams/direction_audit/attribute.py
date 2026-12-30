"""Integer per-sale floor accounting on twelve preselected PIP-96 histories."""
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import product
import csv
import io
import json
from pathlib import Path
import sys

DIR=Path(__file__).resolve().parent
SOURCE=DIR.parent/"solana_range"
HASH="54b7c14e6bf7afed0f566154ab27d2aeb305a3ce23ed2c36d2f6d542aeb2f2b3"
SCOPE={
    "Plan.md":"f7ce0bea8876524a8f55f7a048ec6287b06144103b1143bbcbc694e0ccb0d5bc",
    "Before.md":"68de0f2d01b6fb3d8a5e98f3d06dbc8480ae3f857c7b70b99d769619f7e76796",
    "Schema.md":"b0939e8eb76b5abc9f1aa44141020ce7b0071de45e1614534e90b4f6afc06431"}
TICKS=10**11
SCALE=100000
P=620000
INITIAL=8*TICKS
FEE=50000*6129
DEPOSIT=754475*6129
POLICIES={"standard":50,"stress":150}
RULES=("recovery","continuation")
NAMES=("JUPUSDT","PYTHUSDT","RAYUSDT")
def epoch(y,m):
    return int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())
START,MID,END=epoch(2024,4),epoch(2025,8),epoch(2026,12)
WINDOWS={"continuous":(START,END),"first":(START,MID),"second":(MID,END)}
FIELDS=("count","price","conversion","fees","deposits","net","gross","principal","hours")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def strict_load(blob):
    def clean(seq):
        pairs=dict(seq)
        assert len(seq)==len(pairs)
        return pairs
    return json.loads(blob,object_pairs_hook=clean)


def integer(x,lo=0):
    assert type(x) is int and x>=lo
    return x


def price_pair(entry,exit_price,bps):
    # Never round the acquired quantity or pre-round raw proceeds.
    raw_num=P*integer(exit_price,1)
    raw_den=integer(entry,1)
    fixed=raw_num//raw_den
    converted=raw_num*(10000-bps)**2//(100000000*raw_den)
    return fixed,converted


def opens(cash,new,bps,fee=FEE):
    basis=P*SCALE+(DEPOSIT if new else 0)+fee
    unchanged=price_pair(1,1,bps)[1]*SCALE
    return (basis<=80*TICKS//100 and 10*basis<=cash and basis<=cash and
            100*(unchanged-2*fee)>=95*P*SCALE and
            min(97*P*SCALE,100*unchanged)-100*fee>85*basis)


def stops(entry,low,new,bps,fee=FEE):
    basis=P*SCALE+(DEPOSIT if new else 0)+fee
    return 100*(price_pair(entry,low,bps)[1]*SCALE-fee)<=85*basis


def observed_record(t,first,bps):
    deposit=DEPOSIT if first else 0
    assert integer(t["deposit"])==deposit and integer(t["debit"])==P*SCALE+FEE+deposit
    if t["reason"] in ("exit_missing","held_missing"):
        assert all(t[x] is None for x in ("exit","exit_price","net","gross","duration"))
        return None
    assert t["reason"] in ("time","stop")
    hours=integer(t["duration"],1)
    assert hours<=48 and t["exit"]==t["entry"]+3600*hours
    a,b=t["entry_price"],t["exit_price"]
    raw,gross=price_pair(a,b,bps)
    assert 0<=gross<=raw and integer(t["gross"])==gross*SCALE
    if t["reason"]=="stop":
        assert stops(a,b,first,bps)
    else:
        assert hours==48
    change=(raw-P)*SCALE
    drag=(raw-gross)*SCALE
    net=change-drag-2*FEE-deposit
    assert type(t["net"]) is int and net==t["net"]==t["gross"]-FEE-t["debit"]
    return (1,change,drag,2*FEE,deposit,net,gross*SCALE,P*SCALE,hours)


def rounded(rows,bps,summary):
    # One exact rational sum, followed by the relevant floor for each
    # account-level control. Per-sale rounding above remains authoritative.
    ratio=Fraction((10000-bps)**2,100000000)
    exact=[Fraction(P*t["exit_price"],t["entry_price"]) for t in rows]
    total=sum(exact,Fraction(0))
    first=sum(map(int,exact))
    second=summary["gross"]//SCALE
    assert first==summary["price"]//SCALE+P*len(rows)
    assert second==sum(int(x*ratio) for x in exact)
    assert first-second==summary["conversion"]//SCALE
    double=sum(int(int(x)*ratio) for x in exact)
    data=dict(raw_sum_floor=int(total),gross_sum_floor=int(total*ratio),raw_gap=int(total)-first,
              gross_gap=int(total*ratio)-second,actual_drag=first-second,
              drag_account_floors=int(total)-int(total*ratio),drag_sum_floor=int(total*(1-ratio)),
              drag_floor_sum=sum(int(x*(1-ratio)) for x in exact),double_floor_gross=double,
              double_floor_shortfall=second-double)
    assert all(0<=data[k]<=max(0,len(rows)-1) for k in ("raw_gap","gross_gap"))
    assert 0<=second-double<=len(rows)
    assert data["drag_account_floors"]-data["actual_drag"]==data["raw_gap"]-data["gross_gap"]
    return data


def account(r,start,end,bps):
    seen=set()
    split={label:dict.fromkeys(FIELDS,0) for label in ("all_sales","time","stop")}
    digestor=sha256()
    priced=[]
    cash=INITIAL
    pending=0
    prior_exit=start-1
    for i,t in enumerate(r["trades"]):
        assert not pending
        decision=integer(t["decision"])
        assert start<=decision and prior_exit<decision and decision+49*3600<end
        assert decision%21600==0 and integer(t["entry"])==decision+3600
        assert t["symbol"] in NAMES
        first=t["symbol"] not in seen
        assert opens(cash,first,bps)
        seen.add(t["symbol"])
        parts=observed_record(t,first,bps)
        cash-=t["debit"]
        if parts is None:
            pending=t["debit"]
            continue
        assert t["exit"]<end
        prior_exit=t["exit"]
        priced.append(t)
        cash+=t["gross"]-FEE
        assert cash>=0
        for label in ("all_sales",t["reason"]):
            for k,v in zip(FIELDS,parts,strict=True):
                split[label][k]+=v
        evidence=(i,t["entry"],t["exit"],t["reason"],t["entry_price"],t["exit_price"],*parts)
        digestor.update(("|".join(map(str,evidence))+"\n").encode("ascii"))
    a=split["all_sales"]
    for k in FIELDS:
        assert a[k]==split["time"][k]+split["stop"][k]
    for bucket in split.values():
        assert bucket["price"]-bucket["conversion"]-bucket["fees"]-bucket["deposits"]==bucket["net"]
    assert r["status"]==("unresolved" if pending else "resolved")
    assert integer(r["bought"])==len(r["trades"])==len(priced)+bool(pending)
    assert integer(r["sold"])==len(priced)==a["count"]
    assert integer(r["stops"])==split["stop"]["count"]
    assert integer(r["wins"])==sum(t["net"]>0 for t in priced)
    assert integer(r["deposits"])==DEPOSIT*len(seen)
    assert integer(r["fees"])==FEE*(len(r["trades"])+len(priced))
    assert integer(r["duration_hours"])==a["hours"]
    assert integer(r["principal"])==r["bought"]*P*SCALE
    assert integer(r["sales"])==a["gross"]
    assert integer(r["cash"])==cash==INITIAL+a["net"]-pending
    assert cash==INITIAL-r["principal"]-r["fees"]-r["deposits"]+r["sales"]
    assert r["net"]==(None if pending else a["net"])
    assert r["closing"]==(None if pending else cash)
    return dict(**split,rounding_micro=rounded(priced,bps,a),status=r["status"],unmatched_debit=pending,
                net=r["net"],closing=r["closing"],digest=digestor.hexdigest())


def synthetic():
    same=price_pair(1,1,50)
    assert same==(620000,613815) and price_pair(1,1,150)==(620000,601539)
    assert price_pair(3,2,50)==(413333,409210)
    mock=[dict(entry_price=1,exit_price=1)]*2
    gaps=rounded(mock,50,dict(gross=2*613815*SCALE,price=0,conversion=2*6185*SCALE))
    assert gaps["gross_gap"]==1 and gaps["drag_floor_sum"]==12368 and gaps["actual_drag"]==12370
    assert gaps["drag_sum_floor"]==12369 and gaps["drag_account_floors"]==12369
    threshold=10*(P*SCALE+DEPOSIT)
    assert opens(threshold,True,50,0) and not opens(threshold,True,50)
    assert opens(threshold,False,50)
    cut=10*(P*SCALE+DEPOSIT+FEE)
    assert opens(cut,True,50) and not opens(cut-1,True,50)
    assert stops(100,86,False,50) and not stops(100,86,False,50,0)
    assert stops(100,87,False,150) and not stops(100,87,False,50)
    assert stops(100,90,True,50) and not stops(100,90,False,50)
    t=dict(symbol=NAMES[0],entry=START+3600,decision=START,entry_price=100,
           deposit=DEPOSIT,debit=P*SCALE+DEPOSIT+FEE,
           exit=START+49*3600,exit_price=100,duration=48,gross=613815*SCALE,
           net=-6185*SCALE-2*FEE-DEPOSIT,reason="time")
    r=dict(trades=[t],cash=INITIAL+t["net"],closing=INITIAL+t["net"],net=t["net"],
           principal=P*SCALE,sales=t["gross"],fees=2*FEE,deposits=DEPOSIT,sold=1,bought=1,
           status="resolved",wins=0,stops=0,duration_hours=48)
    result=account(r,START,END,50)
    assert result["all_sales"]["price"]==0 and result["all_sales"]["net"]==t["net"]
    for key in ("gross","debit","deposit","net","exit"):
        try:
            account(dict(r,trades=[dict(t,**{key:t[key]+1})]),START,END,50)
        except AssertionError:pass
        else:raise AssertionError(key)
    unknown=dict(t,exit=None,exit_price=None,gross=None,net=None,duration=None,reason="held_missing")
    open_balance=INITIAL-t["debit"]
    unresolved=dict(r,trades=[unknown],sales=0,sold=0,fees=FEE,net=None,closing=None,
                    cash=open_balance,duration_hours=0,status="unresolved")
    incomplete=account(unresolved,START,END,50)
    assert incomplete["unmatched_debit"]==t["debit"] and incomplete["net"] is None
    return dict(single_name_new_fee_flip_cash=threshold,gate_with_fee=cut,
                standard_flat_two_sales=gaps,synthetic_low_gross_micro=price_pair(100,86,50)[1],
                new_only_stop_at_90=True,fee_only_stop_at_86=True,stress_only_stop_at_87=True,
                altered_sale_rows_rejected=5,unmatched_debit_held=True)


def saved(name,blob):
    path=DIR/name
    if path.exists():
        assert path.read_bytes()==blob
    else:
        with path.open("xb") as f:f.write(blob)
    print(name,sha256(blob).hexdigest())


def encode(value):
    return (json.dumps(value,sort_keys=True,indent=2)+"\n").encode("ascii")


def signed_plan():
    assert {k:digest(SOURCE/k) for k in SCOPE}==SCOPE
    return dict(archive=HASH,plans=SCOPE,inputs={k:digest(DIR/k) for k in ("Plan.md","attribute.py","independent.py")},
                controls=synthetic())


def schedules(a,b):
    def key(t):
        return tuple(t[f] for f in ("symbol","entry","entry_price","exit","exit_price","reason"))
    A=[key(t) for t in a["trades"]]
    B=[key(t) for t in b["trades"]]
    prefix=0
    for left,right in zip(A,B):
        if left!=right:break
        prefix+=1
    return dict(standard=len(A),stress=len(B),same_schedule=A==B,same_prefix=prefix,
                common_entry_keys=len({t[:3] for t in A}&{t[:3] for t in B}),
                common_sale_schedules=len(set(A)&set(B)))


def score():
    pin=encode(signed_plan())
    assert (DIR/"Seal.json").read_bytes()==pin
    blob=(SOURCE/"Results.json").read_bytes()
    assert sha256(blob).hexdigest()==HASH
    source=strict_load(blob)["accounts"]
    out={}
    timing={}
    rows=[]
    for period,rule in product(WINDOWS,RULES):
        start,end=WINDOWS[period]
        cases={}
        for name,bps in POLICIES.items():
            path="/".join((period,name,rule,"all"))
            cases[name]=source[path]
            result=account(cases[name],start,end,bps)
            out[path]=result
            for kind in ("all_sales","time","stop"):
                rows.append(dict(period=period,signal=rule,cost=name,group=kind,
                                 status=result["status"],**result[kind]))
        timing[period+"/"+rule]=schedules(cases["standard"],cases["stress"])
    assert len(out)==12 and len(rows)==36
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    tab=buf.getvalue().encode("ascii")
    proof=dict(archive=HASH,scope=sha256(pin).hexdigest(),table=sha256(tab).hexdigest(),
               ticks_per_dollar=TICKS,accounts=out,timing=timing)
    assert (SOURCE/"Results.json").read_bytes()==blob and encode(signed_plan())==pin
    saved("Ledger.csv",tab)
    saved("Attribution.json",encode(proof))


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Requires Python 3.12 -I -B -S")
    if sys.argv[1:]==["--seal"]:saved("Seal.json",encode(signed_plan()))
    elif sys.argv[1:]==["--score"]:score()
    else:print(signed_plan())
