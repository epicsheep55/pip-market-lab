"""PIP-175 release path comparisons. Recompute through every Monday, including refusal dates."""
from collections import defaultdict
from itertools import product
from resize import MODES, FEES, WINDOWS, SMALL, LARGE, INITIAL, run, passive, source
from seal import SOURCE, HERE, load, records, lock, save, freeze, need, digest


def controls():
    summaries = {(r["window"],r["cost"],r["mode"],r["excluded"]):r
                 for r in load(SOURCE/"Accounts.json")}
    comparisons = {}
    for file in ("Sales","Declined","Daily","Decisions"):
        index = defaultdict(list)
        for r in records(SOURCE/(file+".csv")):
            if r["mode"]=="Keep":
                index[r["window"],r["cost"],r["excluded"]].append(r)
        comparisons[file]=index
    return summaries,comparisons


def compare_base(summary,parts,annual,assets,ref,checks):
    want = ref[summary["window"],summary["cost"],"Keep",summary["excluded"]]
    for name,v in want.items():
        if name not in ("best","mode","per_year","per_asset"):
            need(summary[name]==v,("Fixed62 summary",name,summary[name],v))
    need(want["per_year"]==annual and want["per_asset"]==assets,"Period or asset")
    counts={}
    for label,rows in zip(("Sales","Declined","Daily","Decisions"),parts,strict=True):
        if summary["excluded"] and label in ("Daily","Decisions"):
            continue
        baseline=checks[label][summary["window"],summary["cost"],summary["excluded"]]
        need(len(rows)==len(baseline),"Reference length "+label)
        for row,wanted in zip(rows,baseline,strict=True):
            need(all(str(row[k])==v for k,v in wanted.items() if k!="mode"),(label,wanted,row))
        counts[label]=len(rows)
    return counts


def build():
    stamp=freeze()
    code=lock("Code.json",dict(freeze=stamp,files={f:digest(HERE/f) for f in
                      ("resize.py","score.py","test_resize.py","attribute.py")}))
    px,floors=source()
    ref,checks=controls()
    outputs = defaultdict(list)
    reconciled = defaultdict(int)
    passives = {}
    for window,cost,haircut,stake in product(WINDOWS,FEES,(0,15),(LARGE,SMALL)):
        held=passive(px,window,cost,haircut,stake)
        if not haircut and stake==LARGE:
            need(held["final"]==ref[window,cost,"Hold",""]["final"],"Hold check")
        passives[window,cost,haircut,stake]=held["final"]
        outputs["Holds"].append(held)
    for window,cost,mode in product(WINDOWS,FEES,MODES):
        for omit,cut in [("",0),*((t,0) for t in sorted(px)),("",15)]:
            out=run(px,floors,window,cost,mode,omit,cut)
            summary,orders,declines,daily,decisions,annual,assets=out
            if mode=="Fixed62" and cut==0:
                counts=compare_base(summary,out[1:5],annual,assets,ref,checks)
                reconciled["accounts"]+=1
                for k,v in counts.items():
                    reconciled[k]+=v
            summary.update(hold62=None if omit else passives[window,cost,cut,LARGE],
                    hold42=None if omit else passives[window,cost,cut,SMALL],
                    source_replace=ref[window,cost,"Replace",""]["final"] if not omit and not cut else None,
                    source_btc=ref[window,cost,"BTC",""]["final"] if not omit and not cut else None)
            outputs["Accounts"].append(summary)
            outputs["Sales"].extend(orders)
            outputs["Declined"].extend(declines)
            if not omit:
                outputs["Daily"].extend(daily)
                outputs["Decisions"].extend(decisions)
                key=dict(window=window,cost=cost,mode=mode,haircut=cut)
                for year,net in annual.items():
                    result=[o for o in orders if o["exit"][:4]==year]
                    outputs["Years"].append(dict(**key,year=year,sales=len(result),
                        gross=sum(o["gross"] for o in result),fees=sum(o["costs"] for o in result),
                        net=net,denials=sum(d["date"][:4]==year for d in declines)))
                for name in sorted(px):
                    outputs["Assets"].append(dict(**key,ticker=name,net=assets.get(name,0),
                            sales=sum(o["ticker"]==name for o in orders)))
    need(len(outputs["Accounts"])==168 and reconciled["accounts"]==52,"Path count")
    need(all(row["buy_below"]==row["sales"] for row in outputs["Accounts"]),"Reference notional")
    need(min(floors.values())>LARGE,"Minimum test")
    freeze()
    receipts = {name:save(name+".csv",rows) for name,rows in outputs.items()}
    lock("Results.json",dict(code=code,files=receipts,source_reconciliation=reconciled,
         minimums=floors,strict_venue_case=dict(final=INITIAL,buys=0),live_changes=0))
    print("PIP-175 verified",dict(reconciled),"against PIP-173, 168 accounts.")
    return outputs


if __name__=="__main__":
    build()
