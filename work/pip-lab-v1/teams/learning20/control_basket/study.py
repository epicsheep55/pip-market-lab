"""Retrospective ranking diagnostic. Read pinned local evidence, write nothing."""
from datetime import datetime, UTC
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from collections import Counter
import json, math, struct, sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
PLAN = "d3d837205ab89f87072c53b5ccc8bf85434a0b01ac9ef51f643968083b605a62"
IDS = range(1,13)

def require(condition):
    if not condition:
        raise ValueError("invalid evidence")

def read(path, expected):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected)
    return data

def ts(month):
    return int(datetime.fromisoformat(month+"-01").replace(tzinfo=UTC).timestamp())

def choose(earlier):
    if set(earlier) != set(IDS) or None in earlier.values():
        return None
    return min(IDS,key=lambda i:(-earlier[i],i))

def rank_range(scores, winner):
    if scores[winner] is None:
        return [None,None]
    ahead = sum(v is not None and (v > scores[winner] or
                v == scores[winner] and i < winner) for i,v in scores.items())
    return [1+ahead, 1+ahead+sum(v is None for v in scores.values())]

def pair_orders(earlier,later):
    c = Counter(dict(preserved=0,reversed=0,tied=0,unknown=0))
    for i,j in combinations(IDS,2):
        if None in (earlier[i],earlier[j],later[i],later[j]):
            c["unknown"] += 1
        else:
            sign = (earlier[i]-earlier[j])*(later[i]-later[j])
            c["preserved" if sign>0 else "reversed" if sign<0 else "tied"] += 1
    require(sum(c.values()) == 66)
    return dict(c,strict_preservation_bounds=[c["preserved"],c["preserved"]+c["unknown"]])

def check_book(book,arm,left,right,hours,fee_case,meta,tape):
    def price(asset,t,k=0):
        require(meta["start"] <= t < meta["end"] and t%3600 == 0)
        row = meta["symbols"].index(asset)*meta["hours"] + (t-meta["start"])//3600
        return struct.unpack_from("<d",tape,56*row+8*k)[0]
    bp,fee = {"standard":(20,3100),"stress":(50,6200)}[fee_case]
    def net(size,ratio):
        return math.floor(size*((10000-bp)/10000)**2*ratio)-size-2*fee
    require((book["bps"],book["fee"],book["id"],book["group"],book["start"],book["end"])
            == (bp,fee,arm,meta["group"],left,right))
    start,end = ts(left),ts(right)
    sol = next(s for s in meta["symbols"] if s.startswith("SOLUS"))
    benchmark = net(620000,price(sol,end-3600)/price(sol,start+3600))
    require(benchmark==book["hold_sol"])
    cash,prior,profits = 8000000,start-1,[]
    def timing(dec,asset,entry,size):
        require(start <= dec and prior < dec and dec%21600 == 0 and entry==dec+3600)
        require(entry+hours*3600<end and price(asset,entry)>0)
        require(420000 <= size == min(620000,((min(820000,cash//10)-2*fee)//10000)*10000))
    def exit_at(asset,entry):
        opening = price(asset,entry)
        for t in range(entry,entry+hours*3600+1,3600):
            p = price(asset,t)
            if p<=0: return t,"unpriced",None
            if t==entry+hours*3600: return t,"time",p/opening
            if price(asset,t,2)<=.85*opening: return t,"stop",min(.85,p/opening)
    for dec,asset,entry,exit_time,reason,size,ratio,pnl,balance in book["trades"]:
        timing(dec,asset,entry,size)
        t,why,r = exit_at(asset,entry)
        require((t,why)==(exit_time,reason) and r is not None and ratio==round(r,12))
        require(pnl==net(size,r) and cash+pnl==balance)
        cash,prior = balance,t
        profits.append(pnl)
    gap = book["unresolved"]
    if gap is not None:
        timing(gap["decision"],gap["asset"],gap["entry"],gap["size"])
        require(exit_at(gap["asset"],gap["entry"])==(gap["unknown"],"unpriced",None))
    total = None if gap else cash-8000000
    require((len(profits),sum(profits),total)==(book["n"],book["closed_net"],book["net"]))
    deleted = sum(profits)-max(profits) if len(profits)>1 else None
    require(book["without_best"]==deleted)
    return dict(net=total,sales=len(profits),hold_sol=benchmark,
                without_best=None if gap else deleted,missing_exit=bool(gap),
                tickets=sorted({row[5] for row in book["trades"]}),last_exit=prior)

def analyze(rows,labels,dates):
    before = {i:rows["validation","standard",i]["net"] for i in IDS}
    choice = choose(before)
    require(choice is not None)
    after = {i:rows["later","standard",i]["net"] for i in IDS}
    ranking = rank_range(after,choice)
    winner = choose(after)
    v,l,s = [rows[p,c,choice] for p,c in (("validation","standard"),("later","standard"),("later","stress"))]
    def beats(net,target=0):
        return None if net is None or target is None else net>target
    gate = {"still_first":None if ranking[0] is None or ranking[0]==1<ranking[1] else ranking[0]==1,
            "later_stress_positive":beats(s["net"])}
    for phase,row in (("validation",v),("later",l)):
        gate[phase+"_positive"] = beats(row["net"])
        gate[phase+"_beats_SOL"] = beats(row["net"],row["hold_sol"])
        gate[phase+"_without_best_positive"] = beats(row["without_best"])
        gate[phase+"_at_least_100"] = None if row["missing_exit"] else row["sales"]>=100
    return dict(months_utc_left_inclusive=dates[1:],chosen_at_utc=dates[2]+"-01T00:00:00Z",
        selected_id=choice,selected_name=labels[choice-1],later_rank_bounds=ranking,
        missing_later_ids=[i for i in IDS if after[i] is None],
        validation=v,later=l,later_stress=s,tests=gate,
        joint_claim="rejected" if False in gate.values() else "unknown" if None in gate.values() else "passed",
        pair_orders=pair_orders(before,after),validation_net=before,later_net=after,
        hindsight_only=None if winner is None else dict(id=winner,name=labels[winner-1],
          net=after[winner],advantage_over_locked=after[winner]-after[choice],
          tied_for_first=sum(v==after[winner] for v in after.values())))

def main():
    require(sys.version_info[:2]==(3,12))
    read(HERE/"Plan.md",PLAN)
    receipt=json.loads(read(LAB/"run01/receipt.json",RECEIPT))
    protocol=json.loads(read(LAB/"protocol.json",receipt["plan"]))["data"]
    read(LAB/"Study.md",protocol["spec"])
    data={}
    for r in receipt["records"]:
        i=r["worker"]
        arm=json.loads(read(LAB/f"run01/arm-{i:02}.json",r["sha"]))
        require(arm["arm"]==i and arm["plan"]==receipt["plan"])
        data[i]=arm["books"]
    require(set(data)==set(IDS))
    output=dict(units="integer microdollars, changes relative to $8",sources=dict(
        plan=PLAN,receipt=RECEIPT,protocol=receipt["plan"],script=sha256(Path(__file__).read_bytes()).hexdigest()))
    for group,dates in protocol["periods"].items():
        source=protocol["sources"][group]
        meta=json.loads(read(LAB/f"inputs/{group}.json",source["json"]))
        tape=read(LAB/f"inputs/{group}.bin",source["bin"])
        rows={}
        for i in IDS:
            books=data[i][group]
            require(books["duration"]==protocol["hours"][i-1] and books["label"]==protocol["arms"][i-1])
            for b in books["outcomes"]:
                phase,case=b["phase"],b["scenario"]
                if phase=="explore" or case=="lower": continue
                left,right = dates[1:3] if phase=="validation" else dates[2:4]
                require((phase,case,i) not in rows)
                rows[phase,case,i]=check_book(b,i,left,right,books["duration"],case,meta,tape)
        require(len(rows)==48)
        result=analyze(rows,protocol["arms"],dates)
        result["checked"] = dict(books=len(rows),priced_sales=sum(v["sales"] for v in rows.values()),
                                  missing_exits=sum(v["missing_exit"] for v in rows.values()))
        output[group]=result
    print(json.dumps(output,indent=2,sort_keys=True,allow_nan=False))

if __name__=="__main__":
    main()
