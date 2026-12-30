"""Preserve original rejected tables. Rebuild only review labels and omission details."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import *
from verify import PINS

PROOF=HERE/"Recheck.json"
OUTPUT=HERE/"checked"


def deps():
    pins=dict(PINS)
    pins["verify.py"]="93f2b7bf56c7341260ab234a3749ceea6660f1259d48df5bf1c07a6d5eef05b3"
    for name,pin in pins.items():
        read(HERE/name,pin)
    for name in ("Correction.md","repair.py"):
        pins[name]=digest(read(HERE/name))
    validate(PINS["Seal.json"])
    return pins


def pathrow(f):
    return list(csv.DictReader(io.StringIO(read(OUT/(f+".csv")).decode("ascii"))))


def amended(positions,key,last):
    return {b.D for b in positions if b.E < last and b.symbol==key}


def changes():
    paper=[Purchase(0,H,"BTC",1,1,1,1,1,1),Purchase(6*H,7*H,"SOL",1,1,1,1,1,1),
           Purchase(12*H,13*H,"BTC",1,1,1,1,1,1)]
    need(amended(paper,"BTC",13*H)=={0} and amended(paper,"BTC",14*H)=={0,12*H},"range")
    need(amended(paper,"ZEC",14*H)==set(),"unknown")
    need(amended(paper,None,14*H)==set(),"no positive")
    need(amended(paper,"SOL",8*H)=={6*H},"no exit yet")
    return deps()


def prepare():
    need(not PROOF.exists() and not OUTPUT.exists(),"prior recheck")
    stamp=dict(time=datetime.now(UTC).isoformat(),files=changes())
    print("frozen",save(PROOF,encoded(stamp)))


def replay(pin,check):
    need(changes()==json.loads(read(PROOF,pin))["files"],"changed inputs")
    if not check:
        OUTPUT.mkdir()
    bars=market()
    terms=lot_rules()
    sig={t:choose(bars,t) for t in range(START,END,6*H)}
    orig_scans=pathrow("Reviews")
    orig_omit=pathrow("Without")
    count=Counter()
    orders=[]
    fills=[]
    oldrows=[]
    fixedscans=[]
    revised=[]
    audit=[]
    for slots,bp,rule in product((1,3),(10,40),("patient","immediate")):
        case=Scenario(slots,bp,rule)
        tags=case.labels()
        full=play(case,bars,terms,sig)
        orders.extend({**tags,**b._asdict()} for b in full.buys)
        fills.extend({**tags,**f._asdict()} for f in full.fills)
        for x in full.scans:
            oldrows.append({**tags,**x._asdict()})
            last=x.D+25*H>=END
            alternate="late" if last else x.state
            fixedscans.append(dict(**tags,D=x.D,symbol=x.symbol,state=x.state,budget=x.budget,
                                   occupied=x.slots,original_cash=x.original_cash,clock_first=alternate))
            if x.state!=alternate:
                need(x.state=="full" and x.slots==case.slots and last,"ambiguous reason")
                count["overlap"]+=1
        for end,category in product((CHECK,PRIOR),("trade","name","month")):
            orig=orig_omit[len(revised)]
            need(orig["slots"]==str(slots) and orig["bp"]==str(bp) and orig["rule"]==rule and
                 orig["by"]==category and int(orig["months"])==(12 if end==CHECK else 16),"key")
            v=orig.copy()
            if category=="name":
                key=orig["choice"] or None
                gone=amended(full.buys,key,end)
                keep={b.D:b.symbol for b in full.buys if b.E<end and b.D not in gone}
                need(key not in keep.values(),"still held")
                rerun=play(case,bars,terms,None,end=end,subset=keep,detail=False)
                pos=rerun.points[end-H]
                need(pos.settled-STARTING==Z(orig["net"]),"economic result changed")
                need(sum((x.net for x in full.fills if x.t<end and x.D in gone),ZERO)==Z(orig["omitted_net"]),
                     "realized omission")
                v.update(omitted=len(gone),available=len(keep),accepted=len(rerun.buys),
                         rejected=len(keep)-len(rerun.buys),closed=sum(x.left==0 for x in rerun.fills),
                         open_cost=pos.basis,queued=pos.queued)
                diff=[
                    k for k in ("omitted","available","accepted","rejected","closed","open_cost","queued")
                    if Z(orig[k])!=Z(v[k])]
                if diff:
                    need(end==CHECK and key=="TAO" and diff==["omitted","available","accepted","open_cost"],
                         "scope of repair")
                    audit.append(dict(**tags,months=orig["months"],name=key,old_drop=orig["omitted"],new_drop=v["omitted"],
                                      old_available=orig["available"],new_available=v["available"],
                                      old_accepted=orig["accepted"],new_accepted=v["accepted"],
                                      old_open_cost=orig["open_cost"],new_open_cost=v["open_cost"],net=orig["net"]))
            revised.append(v)
    need(len(audit)==6 and count["overlap"]==4 and len(revised)==len(orig_omit)==48,"scope")
    for name,rows in (("Reviews",oldrows),("Orders",orders),("Sales",fills)):
        need(csvfile(rows)==read(OUT/(name+".csv")),"prior reproduction")
    need(len(fixedscans)==len(orig_scans) and all(str(x["occupied"])==old["slots"]
          for x,old in zip(fixedscans,orig_scans)),"original occupancy")
    at={}
    for name,records in (("Reviews",fixedscans),("Without",revised),("Changes",audit)):
        at[name+".csv"]=save(OUTPUT/(name+".csv"),csvfile(records),check)
    need(changes()==json.loads(read(PROOF,pin))["files"],"changed inputs")
    out=dict(pin=pin,files=at,changed_exclusions=len(audit),unchanged_net=len(revised),
             reason_overlap=count["overlap"],decisions=len(fixedscans))
    print("compared" if check else "published",save(OUTPUT/"Receipt.json",encoded(out),check))


if __name__=="__main__":
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),
         "isolated Python 3.12")
    args=sys.argv[1:]
    if args==["seal"]:
        prepare()
    elif len(args)==2 and args[0] in ("run","check"):
        replay(args[1],args[0]=="check")
    else:
        raise ValueError("Expected seal, run PIN or check PIN")
