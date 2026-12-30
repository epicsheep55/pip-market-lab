"""Post-receipt timing check. Distinguish missing event seconds from missing reference pools."""
from datetime import datetime,UTC
from pathlib import Path
from collections import Counter,defaultdict
from itertools import groupby
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from recount import unpack,precheck
from check import require,safe,digest,OWN,memory,write_once,clock

DAY=int(datetime(2026,10,15,tzinfo=UTC).timestamp())
parts=(("selection",300,600),("before_buy",600,605),("buy",605,665),
       ("between",665,1505),("sell",1505,1565),("after_sell",1565,3000))

def pins():
    require(precheck()==json.loads(safe(OWN/"Recount-seal.json"))["pins"],"preflight")
    main=digest(OWN/"Receipt.json")
    recount=digest(OWN/"Recount.json")
    require(main=="e7e1ee17ba617c93be3a77abad930b78bac38edbca5bb71d51547e9613947dd6" and
            recount=="8054e226c5e3d9b89942f928cc86cfbaa543a26467d9783aade0d9b2ad2d41e8","prior aggregate")
    return dict(receipt=main,recount=recount,code=digest(Path(__file__)))

def scan():
    pre=pins()
    require(pre==json.loads(safe(OWN/"Timing-seal.json"))["pins"],"timing seal")
    rows=unpack("o","ts slot idx venue failed migration_pool pool")
    by_second=defaultdict(Counter)
    pools=defaultdict(set)
    transactions=defaultdict(set)
    lead=None
    jumps=[]
    slot_last=None
    prev=None
    leader=Counter()
    for ts,block in groupby(rows,lambda row:row[0]):
        dt=ts-DAY
        if not 300<=dt<3000:continue
        if dt>=600 and lead is None:
            lead=min(pools,key=lambda p:(-len(pools[p]),-len(transactions[p]),p))
        count=by_second[dt]
        for _,slot,idx,venue,failed,migration,pool in block:
            if prev is not None and dt>prev+1:
                jumps.append(dict(first_absent_utc=clock(DAY+prev+1),end_exclusive_utc=clock(DAY+dt),
                                  seconds=dt-prev-1,unrepresented_intermediate_slots=slot-slot_last-1))
            prev=dt
            if slot_last!=slot:
                count["observed_slots"]+=1
                slot_last=slot
            count["all"]+=1
            if failed:continue
            count["landed"]+=1
            if venue!="pumpswap":continue
            count["pumpswap_landed"]+=1
            if not migration:continue
            count["migration"]+=1
            if dt<600:
                pools[pool].add(slot)
                transactions[pool].add((slot,idx))
            if pool in pools:count["candidate"]+=1
            if pool==lead:
                if 605<=dt<665:leader["buy"]+=1
                if 1505<=dt<1565:leader["sell"]+=1
    areas={}
    for group,a,b in parts:
        d=dict(start=clock(DAY+a),stop=clock(DAY+b),seconds=b-a)
        for k in ("all","landed","pumpswap_landed","migration","candidate","observed_slots"):
            qty=[by_second[t][k] for t in range(a,b)]
            d[k]=dict(total=sum(qty),empty=qty.count(0),min=min(qty),max=max(qty))
        areas[group]=d
    review=json.loads(safe(OWN/"Receipt.json"))
    require(sum(entry["seconds"] for entry in jumps)==review["coverage"]["observed_empty_seconds"],"missing seconds")
    require(sum(d["all"]["total"] for d in areas.values())==review["coverage"]["attempts"],"event coverage")
    require(sum(d["migration"]["total"] for d in areas.values())==review["filters"]["kept"],"migration flags and held universe")
    require(areas["selection"]["migration"]["total"]==review["selection"]["ranking"]["preselection_events"],"activity")
    require((len(pools[lead]),len(transactions[lead]))==(1312,4002),"activity leader")
    for window in ("buy","sell"):
        require(areas[window]["candidate"]["total"]==review["selection"]["event_windows"][window+"_candidate_events"],"window")
        require(bool(leader[window])==(review["selection"]["ranking"]["lead"]["references"][window]!="absent"),"leader match")
    require(pre==pins(),"changed input")
    return dict(seal=digest(OWN/"Timing-seal.json"),gaps=jumps,intervals=areas,leader_events_in_window={k:leader[k] for k in ("buy","sell")})

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:write_once(OWN/"Timing-seal.json",dict(utc=datetime.now(UTC).isoformat(),pins=pins()))
    elif sys.argv[1:]==["check"]:
        write_once(OWN/"Timing.json",scan())
        print("Working set peak",memory())
    else:raise ValueError("seal or check")
