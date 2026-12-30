"""After-the-fact source corroboration. Compare saved evidence only."""
from pathlib import Path
from datetime import datetime, UTC
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from evidence import LAB,read,digest,emit,json_data,require
from compare import load_csv,verify_receipts


def seal():
    files=verify_receipts()
    files.update({n:digest(ROOT/n) for n in ("Context.md","context.py","Agreement.json","../../fee_model/README.md","../../field/README.md")})
    path=ROOT/"ContextSeal.json"
    if sys.argv[1:]==["seal"] and not path.exists():
        emit(path.name,json_data(dict(sha256=files,utc=datetime.now(UTC).isoformat())))
    require(files==read(path)["sha256"],"context sources")


def checked():
    grid={(r["key"],r["bp"],r["f"]):r for r in load_csv(ROOT/"Grid.csv")}
    sales=load_csv(ROOT/"Sales.csv")
    contexts={}
    for key,r in read(ROOT/"Coverage.json").items():
        if r["status"]!="ELIGIBLE":
            continue
        arm=read(LAB/"run01"/f'arm-{r["id"]:02d}.json')
        original=arm["books"][r["group"]]["outcomes"]
        fixed=[e for e in sales if e["key"]==key]
        rates={}
        for label,bp,f in (("lower",10,310),("standard",20,3100),("stress",50,6200)):
            source,=[item for item in original if item["phase"]==r["phase"] and item["scenario"]==label]
            require((source["bps"],source["fee"])==(bp,f),"archived price case")
            actual={(q[0],q[1],q[2],q[3],q[4]):q for q in source["trades"]}
            require(len(actual)==len(source["trades"]),"unique original decisions")
            same=changed=absent=0
            for e in fixed:
                idx=tuple(e[k] for k in ("decision","symbol","entry","sale","reason"))
                if idx not in actual:
                    absent+=1
                elif e["principal"]!=actual[idx][5]:
                    changed+=1
                else:
                    same+=1
                    require(actual[idx][7]==e[f"base_{bp}"]-2*f,"individual recorded amount")
            exact=not absent and not changed and len(actual)==len(fixed)
            if exact:
                require(source["net"]==grid[key,bp,f]["net"] and source["hold_sol"]==grid[key,bp,f]["sol"],"same archive endpoint")
            rates[label]=dict(same_size=same,different_size=changed,absent=absent,archived_count=len(actual),identical=exact)
        contexts[key]=rates
    stats={label:{k:sum(x[label][k] for x in contexts.values())
                    for k in ("same_size","different_size","absent","archived_count","identical")}
           for label in ("standard","lower","stress")}
    pairs=read(ROOT/"Joint.json")
    fee_example=21000*60*1000000//1000000000
    require(fee_example==1260,"illustrative fixed scale")
    readings={}
    for pair in sorted({r["pair"] for r in pairs}):
        available={r["bp"]:r["with_best_test_cap"] for r in pairs if r["pair"]==pair}
        passing=sorted(k for k,v in available.items() if v is not None and v>=310)
        readings[pair]=dict(at_lower_fixed_passing_bp=passing,limits_per_leg={str(k):available[k] for k in (0,1,10,15,16,20)})
    return dict(context_seal=digest(ROOT/"ContextSeal.json"),reconciled_cases=contexts,totals=stats,
                paired_limits_after_winner_removal=readings,separate_fee_example_microdollars=fee_example,
                caveat="Cost scale only. An unrelated illustrative network fee does not price a Binance ticket.")


if __name__=="__main__":
    require(sys.argv[1:] in (["seal"],["run"]),"seal or run")
    seal()
    if sys.argv[1:]==["run"]:
        data=checked()
        emit("Context.json",json_data(data))
        print(data["totals"],data["paired_limits_after_winner_removal"])
