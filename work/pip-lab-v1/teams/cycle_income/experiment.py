"""Guarded, reproducible PIP-221 aggregate market-cycle scoring."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import interpreter, precommit, pin, load, HOME, table, save, sha, read, require, GOAL, START
from portfolio import BP, PRIMARY, FRESH, CASES, HEAD, Book
import json

PROTOCOL="91478c7fdca4e9510f0df298a01e99fae59f743501dd44e44ff605b19eb170c5"
CODE=("archive.py","portfolio.py","experiment.py","tests.py","Preflight.json")
def code_spec():
    require(pin("Protocol.json",precommit())==PROTOCOL,"protocol")
    return {k:sha(read(HOME/k))for k in CODE}|{"Protocol.json":PROTOCOL}

def compare_original(book,old):
    """Compare exact candidate and hold chronologies. Report differences, never silently change dates."""
    period,bp,case=book.key
    mode={"keep":"Keep","hold":"Hold"}[case]
    def select(row):
        return (row["window"],row["cost"],row["mode"],row["excluded"])==(period,"standard" if bp==20 else "stress",mode,"")
    history=[(r["ticker"],r["entry"],r["exit"],r["reason"])for r in old["Sales.csv"] if select(r)]
    current=[(r[4],str(r[5]),str(r[6]),r[7])for r in book.sales]
    signals=[(r["date"],r["known_close"],int(r["positive"]),r["top3"],r["open_after"])for r in old["Decisions.csv"]if select(r)]
    votes=[(str(d),str(s),k,c,h)for _,_,_,d,s,k,c,h in book.votes]
    require([v[:4]for v in signals]==[v[:4]for v in votes],"different weekly selection")
    return {"period":period,"bp":bp,"case":case,"legacy_count":len(history),"current_count":len(current),
            "missing":sorted(set(history)-set(current)),"added":sorted(set(current)-set(history)),
            "same_sales_in_order":history==current,"signals":len(signals),"same_positions":signals==votes}

def assemble(prices, periods,old=None):
    results={k:[] for k in HEAD};bridges=[]
    for label,window in periods.items():
        for bp in BP:
            baseline=Book(prices,label,bp,"keep",window).calculate()
            for case in CASES:
                if case=="keep":run=baseline
                else:
                    drop=baseline.best_asset if case=="no_asset" else ""
                    skip=baseline.skip if case=="no_sale" else None
                    run=Book(prices,label,bp,case,window,drop,skip).calculate()
                    if drop:require(drop not in run.by_asset,"asset was bought again")
                    if skip:require(not any((r[5],r[4])==skip for r in run.sales),"best entry present")
                if old and label in ("early","later") and case in ("keep","hold"):
                    bridges.append(compare_original(run,old))
                if label in FRESH:require(len(run.months)==12,"rolling window")
                for out,rows in [("Sales",run.sales),("Months",run.months),("Daily",run.daily),
                        ("Votes",run.votes),("Limits",run.alerts)]:
                    results[out].extend(rows)
                results["Accounts"].append(run.account)
                results["Details"].append(run.info)
    return results,bridges

def art(results):
    return {k+".csv":table(HEAD[k],rows)for k,rows in results.items()}

def score(create):
    locked=pin("Code.json",code_spec())
    px,previous=load()
    runs,bridge=assemble(px,PRIMARY|FRESH,previous)
    require(len(runs["Accounts"])==750 and len(bridge)==8,"account scope")
    require(len(runs["Months"])==(48+35+83+72*12)*10,"case-month scope")
    require(len(runs["Daily"])==2*((PRIMARY["full"][1]-PRIMARY["full"][0]).days+1)*10,"main account days")
    outputs=art(runs)
    outputs["Originals.json"]=bridge
    require(locked==pin("Code.json",code_spec()),"method changed")
    receipt={"protocol":PROTOCOL,"code":locked,"counts":{k:len(r)for k,r in runs.items()},
             "outputs":{k:save(k,v,create)for k,v in outputs.items()}}
    print("Results",save("Results.json",receipt,create),receipt["counts"])
    print("Earlier dates exact",sum(c["same_sales_in_order"]for c in bridge),"/",len(bridge))
    for r in runs["Accounts"]:
        if r[0] in PRIMARY and r[1]==20:
            print(r[0],r[2],r[4],r[7],r[8],r[11],r[12],r[13],r[16],r[17],r[23],r[24])
    for bp in BP:
        for case in CASES:
            a=[r for r in runs["Accounts"] if r[0] in FRESH and r[1]==bp and r[2]==case]
            best=max(a,key=lambda r:r[11]);worst=min(a,key=lambda r:r[11])
            print(bp,case,sum(r[11]>=12*GOAL for r in a),best[0],best[11],worst[0],worst[11],max(r[4]for r in a))
    return receipt

if __name__=="__main__":
    interpreter()
    stage,=sys.argv[1:]
    if stage=="lock":print("Scoring code",pin("Code.json",code_spec(),True))
    elif stage in ("score","check"):score(stage=="score")
    else:raise ValueError("lock, score or check")
