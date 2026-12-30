"""Reconcile a change in price terms, stake and lot membership without replaying new signals."""
from collections import Counter,defaultdict
from itertools import product
from resize import WINDOWS,FEES,MODES,fill,INITIAL
from seal import HERE,records,load,need,digest,lock,save


def identity(r):
    return (r["ticker"],r["entry"],r["exit"],r["reason"])


def key(r):
    return (r["window"],r["cost"],r["mode"],int(r["haircut"]))


def reprice(r,cost,haircut):
    gross,net,_ = fill(int(r["stake"]),int(r["num"]),int(r["den"]),cost,haircut)
    fixed=2*FEES[cost][1]
    return (gross,fixed,gross-fixed-net,net)


def subtract(values,other):
    return tuple(x-y for x,y in zip(values,other,strict=True))


def combine(vectors):
    if not vectors:
        return (0,0,0,0)
    return tuple(map(sum,zip(*vectors,strict=True)))


def compare(family,base,changed,a,b):
    w,c,m,h=key(base)
    w1,c1,m1,h1=key(changed)
    need(w==w1,"Different periods")
    x={identity(r):r for r in a}
    y={identity(r):r for r in b}
    need(len(x)==len(a) and len(y)==len(b),"Duplicate lot identity")
    ctx=dict(family=family,window=w,from_cost=c,to_cost=c1,from_mode=m,to_mode=m1,
             from_haircut=h,to_haircut=h1)
    common,added,removed=x.keys()&y.keys(),y.keys()-x.keys(),x.keys()-y.keys()
    direct=combine([subtract(reprice(r,c1,h1),reprice(r,c,h)) for r in a])
    shared=combine([subtract(reprice(y[t],c1,h1),reprice(x[t],c1,h1)) for t in common])
    more=combine([reprice(y[t],c1,h1) for t in added])
    gone=combine([tuple(-v for v in reprice(x[t],c1,h1)) for t in removed])
    summary = dict(**ctx,from_sales=len(a),to_sales=len(b),common=len(common),
            resized=sum(x[t]["stake"]!=y[t]["stake"] for t in common),
            added=len(added),removed=len(removed),
            from_final=base["final"],to_final=changed["final"],
            add_wins=sum(int(y[t]["net"])>0 for t in added),
            add_best=max([0]+[int(y[t]["net"]) for t in added]))
    total=combine([direct,shared,more,gone])
    for tag,values in [("direct",direct),("shared",shared),("added",more),("removed",gone),("delta",total)]:
        need(values[0]-values[1]-values[2]==values[3],"Cost components")
        for name,v in zip(("gross","fixed","variable","net"),values,strict=True):
            summary[tag+"_"+name]=v
    for i,name in enumerate(("gross","fixed","variable_drag","net")):
        need(total[i]==int(changed[name])-int(base[name]),"Mismatch "+name)
    summary["same_lots_new_cost"]=int(base["final"])+direct[-1]
    summary["feedback_net"]=total[-1]-direct[-1]
    summary["extra_except_best"]=more[-1]-summary["add_best"]
    return summary


def run():
    release=load(HERE/"Results.json")["sealed"]
    need(digest(HERE/"attribute.py")==load(HERE/"Code.json")["sealed"]["files"]["attribute.py"],
         "Unsealed method")
    all_rows={}
    for name in ("Accounts","Sales"):
        path=HERE/(name+".csv")
        need(digest(path)==release["files"][name]["sha256"],name)
        all_rows[name]=records(path)
    accounts={key(r):r for r in all_rows["Accounts"] if not r["excluded"]}
    lots=defaultdict(list)
    for r in all_rows["Sales"]:
        if not r["excluded"]:
            lots[key(r)].append(r)
    out=[]
    def add(kind,a,b):
        out.append(compare(kind,accounts[a],accounts[b],lots[a],lots[b]))
    for w,c,h in product(WINDOWS,FEES,(0,15)):
        for a,b in (("Fixed62","Flexible"),("Fixed42","Flexible"),("Fixed62","Fixed42")):
            add("size",(w,c,a,h),(w,c,b,h))
    for w,m in product(WINDOWS,MODES):
        for h in (0,15):
            add("stress",(w,"standard",m,h),(w,"stress",m,h))
        for c in FEES:
            add("adverse",(w,c,m,0),(w,c,m,15))
    checks=[]
    for w,c,m in product(WINDOWS,FEES,MODES):
        primary=accounts[w,c,m,0]
        omitted=[r for r in all_rows["Accounts"] if r["excluded"] and key(r)==(w,c,m,0)]
        need(len(omitted)==12,"Omissions")
        low=min(omitted,key=lambda r:int(r["final"]))
        best=max(omitted,key=lambda r:int(r["final"]))
        standard_sizes=[accounts[w,c,other,0] for other in MODES if other!=m]
        flags=dict(hundred=int(primary["sales"])>=100,above_cash=int(primary["final"])>INITIAL,
            above_hold=int(primary["final"])>int(primary["hold62"]),
            above_matched=int(primary["final"])>int(primary["hold42" if m=="Fixed42" else "hold62"]),
            above_source_replace=int(primary["final"])>int(primary["source_replace"]),
            after_best=int(primary["without_best"])>0,after_year=int(primary["without_year"])>0,
            robust_omissions=int(low["net"])>0,
            leads_both=all(int(primary["final"])>int(r["final"]) for r in standard_sizes),
            drawdown_no_larger=all(float(primary["drawdown_pct"])<=float(r["drawdown_pct"]) for r in standard_sizes),
            above_cash_adverse=int(accounts[w,c,m,15]["net"])>0)
        checks.append(dict(window=w,cost=c,mode=m,final=primary["final"],worst_exclusion=low["excluded"],
            worst_final=low["final"],best_exclusion=best["excluded"],best_final=best["final"],
            positive_omissions=sum(int(r["net"])>0 for r in omitted),
            above_cash_and_100=sum(int(r["net"])>0 and int(r["sales"])>=100 for r in omitted),
            **{k:int(v) for k,v in flags.items()},all_screens=int(all(flags.values()))))
    lock("Attribution.json",dict(inputs=digest(HERE/"Results.json"),comparison=save("Effects.csv",out),
                                  gates=save("Screens.csv",checks)))
    print("Reconciled",len(out),"effects and",len(checks),"screens.")


if __name__=="__main__":
    run()
