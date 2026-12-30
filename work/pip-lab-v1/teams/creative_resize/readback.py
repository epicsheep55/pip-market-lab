"""PIP-175 paired checks using the independent matched lots and the actual scheduled purchases."""
from collections import Counter,defaultdict
from seal import HERE,load,digest,records,save,lock,need


def readback():
    result=load(HERE/"Results.json")["sealed"]
    def get(name):
        path=HERE/(name+".csv")
        need(digest(path)==result["files"][name]["sha256"],name)
        return records(path)
    reviewed=HERE/"independent/Pairs.csv"
    def k(r):
        return r["window"],r["cost"],r["excluded"],r["mode"]
    accounts={k(r):r for r in get("Accounts") if r["haircut"]=="0"}
    paired=[]
    for r in records(reviewed):
        if r["haircut"]!="0" or r["mode"]!="Flexible":
            continue
        a,b=accounts[k(r)[:-1]+(r["baseline"],)],accounts[k(r)]
        delta=int(b["final"])-int(a["final"])
        need(delta==int(r["delta"])==sum(int(r[x+"_net"]) for x in ["shared","extra","missing"]),
             "Independent attribution")
        need(int(r["shared"])+int(r["extra"])==int(b["sales"]) and
             int(r["shared"])+int(r["missing"])==int(a["sales"]),"Independent sales")
        paired.append(dict(window=r["window"],cost=r["cost"],excluded=r["excluded"],reference=r["baseline"],
                original=a["final"],flexible=b["final"],delta=delta,shared=r["shared"],extra=r["extra"],
                missing=r["missing"],original_decline=a["drawdown_pct"],flexible_decline=b["drawdown_pct"],
                higher_decline=int(float(b["drawdown_pct"])>float(a["drawdown_pct"])),
                positive=int(int(b["net"])>0),denied_dates_before=a["denied_days"],
                denied_dates_after=b["denied_days"],smaller=b["below62"]))
    need(len(paired)==104,"Omission coverage")
    grouped=[]
    for reference in ("Fixed62","Fixed42"):
        for window in ("early","later"):
            for cost in ("standard","stress"):
                group=[r for r in paired if (r["window"],r["cost"],r["reference"])==(window,cost,reference)
                       and r["excluded"]]
                need(len(group)==12,"Rerank coverage")
                grouped.append(dict(window=window,cost=cost,baseline=reference,
                    higher=sum(r["delta"]>0 for r in group),same=sum(r["delta"]==0 for r in group),
                    lower=sum(r["delta"]<0 for r in group),above_cash=sum(r["positive"] for r in group),
                    more_drawdown=sum(r["higher_decline"] for r in group),
                    higher_with_more_drawdown=sum(r["higher_decline"] and r["delta"]>0 for r in group)))
    baseline=accounts["later","stress","","Fixed62"]
    cut=baseline["first_refusal"]
    sales=get("Sales")
    future=[]
    for r in sales:
        stake,fixed=int(r["stake"]),int(r["fixed"])
        cap=min(int(r["entry_free"]),820_000,int(r["entry_settled"])//10)
        need(cap==int(r["limit"]) and stake+fixed<=cap and 420000<=stake<=620000 and
             stake%10000==0 and int(r["buy_below"])==1,"Entry sizing")
        if r["mode"]=="Flexible":
            need(stake==min(620000,((cap-fixed)//10000)*10000),"Whole cents")
        if r["haircut"]=="0" and k(r)==("later","stress","","Flexible") and r["entry"]>=cut:
            future.append(r)
    need(int(baseline["final"])+sum(int(r["net"]) for r in future)==
         int(accounts["later","stress","","Flexible"]["final"]),"Continuation identity")
    groups=defaultdict(list)
    for r in future:
        groups["size","reduced" if int(r["stake"])<620000 else "full"].append(r)
        groups["date",r["entry"]].append(r)
    closure=[]
    for (kind,key),lots in sorted(groups.items()):
        def total(field):
            return sum(int(r[field]) for r in lots)
        best=max(0,*[int(r["net"]) for r in lots])
        closure.append(dict(group=kind,label=key,count=len(lots),wins=sum(int(r["net"])>0 for r in lots),
                first_entry=min(r["entry"] for r in lots),last_entry=max(r["entry"] for r in lots),
                last_sale=max(r["exit"] for r in lots),gross=total("gross"),fixed=total("fixed"),
                other=total("costs")-total("fixed"),net=total("net"),net_ex_best=total("net")-best))
    lock("Readback.json",dict(scope=digest(HERE/"Readback.md"),code=digest(HERE/"readback.py"),
            reviewed=digest(reviewed),source=digest(HERE/"Results.json"),
            comparisons=save("Omissions.csv",paired),rerank_summary=save("Reranked.csv",grouped),
            by_date=save("Continuation.csv",closure),first_refusal=cut,
            future_orders=len(future),total_sizing_checks=len(sales)))
    print("Checked",len(sales),"debits and",len(paired),"independently paired results")


if __name__=="__main__":
    readback()
