"""Descriptive comparison after scoring. No reranking, selection, or altered returns."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import sys,io,csv,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import csvfile,save
from source import digest, read, Z, ZERO, START, PRIOR, CHECK, H, CHARGE, HERE, market, need

LEAD="d4291b983b91628667becfa4d30714f1348ab1ce0293d31dd484df6c4c31aa35"
REPLICA="d9c1be866251ab19afa13d02e02c4582d6c1c860087f9086bb9a36ff79a4ae21"
AGREE="c57a221e9fa4388a22ebfe9b4aee9f8c358ee06b20e5c494dd307bd611ff3ca7"


def evidence(where,name):
    p=HERE/where
    m=json.loads(read(p/"Receipt.json",LEAD if where=="ledger" else REPLICA))
    fingerprint=m["files"][name]["sha256"] if where=="ledger" else m["sha256"][name]
    return list(csv.DictReader(io.StringIO(read(p/name,fingerprint).decode("ascii"))))


def cohort(sequence,bp,slot,endpoint):
    return [r for r in sequence if int(r["bp"])==bp and int(r["slots"])==slot and
            r["rule"]=="patient" and int(r["t"])<endpoint and r["kind"] in ("buy","sell")]


def trace(receipts,bars):
    paid={}
    units={}
    pnl=defaultdict(lambda:[ZERO]*7)
    for rec in sorted(receipts,key=lambda x:int(x["t"])):
        k=int(rec["D"]),rec["symbol"]
        t=int(rec["t"])
        val=Z(rec["value"])
        q=Z(rec["qty"])
        px=Z(rec["px"])
        if rec["kind"]=="buy":
            need(k not in paid and q>0 and t==k[0]+H,"admission")
            paid[k]=px
            units[k]=q
            need(val==q*px*(1+CHARGE),"debit")
            pnl[k][0]+=val
        elif q:
            units[k]-=q
            need(units[k]==Z(rec["left"]) and val==q*px*(1-CHARGE),"credit")
            credit=val-q*paid[k]*(1+CHARGE)
            move=q*(bars[k[1]][t].o-bars[k[1]][k[0]+H].o)
            fee=CHARGE*q*(px+paid[k])
            execution=move-credit-fee
            need(execution>=0,"fees")
            amounts=pnl[k]
            amounts[1]+=q*paid[k]*(1+CHARGE)
            amounts[2]+=move
            amounts[3]+=fee
            amounts[4]+=execution
            amounts[5]+=credit
            amounts[6]+=1
    return {k:(*v, int(units[k]==0)) for k,v in pnl.items()}


def report(check,accounts,bars):
    detail=[]
    for bp in (10,40):
        for end,months in ((CHECK,12),(PRIOR,16)):
            paths={slot:trace(cohort(check,bp,slot,end),bars) for slot in (1,3)}
            common=set(paths[1])&set(paths[3])
            for n,d in paths.items():
                account=next(r for r in accounts if int(r["bp"])==bp and r["rule"]=="patient"
                    and int(r["slots"])==n and int(r["full_months"])==months)
                need(sum(v[5] for v in d.values())==Z(account["net"]),"net identity")
                need(sum(v[2] for v in d.values())==Z(account["gross"]),"gross identity")
                for label,group in (("both",common),("single_path",set(d)-common)):
                    vals=[sum((d[k][j] for k in group),ZERO) for j in range(8)]
                    total,sold,gross,fees,price,net,orders,closed=vals
                    need(gross-fees-price==net,"attribution")
                    detail.append(dict(months=months,bp=bp,slots=n,group=label,
                        buys=len(group),completed=closed,sales=orders,total_debit=total,
                        realized_cost_basis=sold,unsold_cost=total-sold,gross=gross,
                        fees=fees,price_and_ticks=price,cost=price+fees,net=net))
    return detail


def run(check):
    read(HERE/"Agreement.json",AGREE)
    accounts=evidence("ledger","Accounts.csv")
    bars=market()
    a=report(evidence("ledger","Check.csv"),accounts,bars)
    b=report(evidence("independent","Check.csv"),accounts,bars)
    need(a==b,"independent events")
    print("overlap",save(HERE/"Overlap.csv",csvfile(a),check),len(a))


if __name__=="__main__":
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
         sys.version_info[:2]==(3,12) and sys.argv[1:] in (["save"],["check"]),"mode")
    run(sys.argv[1]=="check")
