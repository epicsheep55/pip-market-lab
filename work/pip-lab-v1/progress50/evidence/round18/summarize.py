"""Independent display arithmetic on completed sales in the retained accounts."""
import calendar
import csv
import hashlib
import io
import json
import sys
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
PINS={
    "Sales.csv":"bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925",
    "Accounts.csv":"3814b6fac5de9d28fcdeae803096a2b4c3493d486bf0cd7fc7a34af9d32bd15f",
    "transfer/Sales.csv":"b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a",
    "transfer/Accounts.csv":"43f5fc581d870d7dcf612b11880f4a632931c9015affab4886cd8ce6d0a4f408",
    "affordable/Sales.csv":"61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
    "affordable/Accounts.csv":"6eab9454af28a1ca664acbca2efe88099c93dd4845c4224a22a318dbf612fd11",
    "support/Sales.csv":"e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33",
    "support/Accounts.csv":"19c9461000d240cb938818e0c6d61c045d293b42809ae0f771a98b4b9149eabd",
    "continuation/Sales.csv":"7846906e047715d9b6daff3ceb7a7aa42ca9ac6249b90a2e9be1e827aba391e4",
    "continuation/Accounts.csv":"bc855b1a123e3ff65047fad9c1babfb80e52359bc1b0a2bac33640ee1d5f23a5",
    "continuation/Agreement.json":"4352f1fad4c9fa19863d510790f8ad9ba70ee2d7384eaa03c4cd6319b698b7d6",
    "ideas/round17/Summary.csv":"c08b78d4ada1ed3b30cafeb74a751a204c99475736fda228529bc3cc352627db",
    "robustness/round17/Windows.csv":"d4c4c3410d777f65f6d1bd60aff7be5de8d121d499e9cdc94b1c606fbef7c1a8",
}
ORIGINAL={"original":"original","robustness/omit_jump":"weekly","costs/impulse":"impulse"}
METHODS=(*ORIGINAL.values(),"size","rotate","both","confirmed","plurality","continuation")
PERIODS={
    "early":(date(2024,7,8),date(2025,7,24),11),
    "later":(date(2025,8,1),date(2026,12,27),16),
    "recent":(date(2026,8,1),date(2026,12,27),4),
}
FEES=("0","200")
KEYS=list(product(METHODS,PERIODS,FEES))
GROUPS=("windows","windows_positive","windows_no_best","windows_no_asset")
FIELDS=("method","period","micro","sales","cash","complete","positive_months","complete_net",
        "best_month","best_net","cash_no_month",*GROUPS)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def rows(rel):
    with (BASE/rel).open(encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def retained(name):
    for folder in ("","transfer/","affordable/","support/","continuation/"):
        for r in rows(folder+name):
            if r["micro"] not in FEES:
                continue
            if folder in ("","transfer/"):
                if r["rule"] not in ORIGINAL or r.get("period","early")!="early":
                    continue
                period={"all":"later","recent":"recent","early":"early"}[r.get("span","early")]
                method=ORIGINAL[r["rule"]]
            elif folder=="continuation/":
                period,method=r["period"],"continuation"
            else:
                period,method=r["period"],r["strategy"]
                if method in ("usual","weekly"):
                    continue
            yield (method,period,r["micro"]),r


def closed_months(period):
    start,finish,n=PERIODS[period]
    result=[]
    for offset in range((finish-start).days+1):
        t=start+timedelta(days=offset)
        if t.day==1 and t.replace(day=calendar.monthrange(t.year,t.month)[1])<=finish:
            result.append(t.strftime("%Y-%m"))
    assert len(result)==n
    return result


def best_month(series):
    positive=[m for m in sorted(series) if series[m]>0]
    return max(positive,key=series.get,default="")


def windows(records):
    # Each window keeps exactly the sale order in the ledger, including partial months.
    if len(records)<100:
        return (None,)*4
    total,one,coin=0,0,0
    for end in range(100,len(records)+1):
        slice_=records[end-100:end]
        cash=sum(n for s,n in slice_)
        top=max([D(0),*(n for s,n in slice_)])
        amounts=Counter()
        for sym,net in slice_:
            amounts[sym]+=net
        total+=cash>0
        one+=cash-top>0
        coin+=cash-max([D(0),*amounts.values()])>0
    return len(records)-99,total,one,coin


def summarize(k,account,book):
    method,period,micro=k
    first,last,_=PERIODS[period]
    assert int(account.get("missing",0))==int(account["unresolved"])==0
    by_month=Counter()
    available=D(8)
    previous=None
    series=[]
    for r in book:
        t=datetime.fromisoformat(r["exit"])
        assert t.tzinfo==timezone.utc and first<=t.date()<=last
        assert not previous or previous<datetime.fromisoformat(r["decision"])
        previous=t
        settled=D(r.get("settled",r.get("closed")))
        net=settled-available
        assert net==D(r["net"])==D(r["credit"])-D(r["debit"])
        available=settled
        by_month[t.strftime("%Y-%m")]+=net
        series.append((r["symbol"],net))
    assert int(account["sales"])==len(series)
    assert D(account["cash"])==available==8+sum(by_month.values())
    complete={m:by_month[m] for m in closed_months(period)}
    leader=best_month(complete)
    removed=complete.get(leader,D(0))
    rolling=windows(series)
    if period=="recent":
        assert rolling==(None,)*4
    return dict(zip(FIELDS,(method,period,micro,len(series),available,len(complete),
        sum(x>0 for x in complete.values()),sum(complete.values()),leader,removed,
        available-removed,*rolling),strict=True))


def reconcile(data):
    # Compare both prior cross-checked methods while preserving the null policy for short records.
    checked=0
    for r in rows("ideas/round17/Summary.csv"):
        for name,prefix in (("continuation","c_"),("plurality","d_")):
            k=name,r["period"],r["micro"]
            item=data[k]
            assert item["complete"]==int(r["complete"]) and item["positive_months"]==int(r[prefix+"positive"]),k
            assert item["best_month"]==r[prefix+"best_month"],k
            assert item["complete_net"]==D(r[prefix+"complete_net"]),k
            assert item["best_net"]==D(r[prefix+"best_net"]),k
            assert item["cash_no_month"]==8+D(r[prefix+"total_ex_best"]),k
            checked+=1
    assert checked==12
    seen=set()
    for r in rows("robustness/round17/Windows.csv"):
        k=r["method"],r["period"],r["micro"]
        item=data[k]
        test={"net":"windows_positive","no_best":"windows_no_best","no_asset":"windows_no_asset"}[r["test"]]
        assert int(r["sales"])==item["sales"]
        assert int(r["windows"])==(item["windows"] or 0),k
        assert (int(r["positive"]) if r["positive"] else None)==item[test],k
        seen.add((*k,test))
    assert len(seen)==36


def calculate():
    for name,pin in PINS.items():
        assert digest((BASE/name).read_bytes())==pin,name
    agreement=json.loads((BASE/"continuation/Agreement.json").read_bytes())
    assert agreement["skipped_unresolved"]==0 and agreement["coverage"]["Accounts"]==12
    assert digest((BASE/"continuation/Receipt.json").read_bytes())==agreement["operator"]
    assert digest((HERE.parent/"round16/calculator/Receipt.json").read_bytes())==agreement["calculator"]
    accounts=list(retained("Accounts.csv"))
    books=defaultdict(list)
    for k,r in retained("Sales.csv"):
        books[k].append(r)
    assert len(accounts)==54 and set(dict(accounts))==set(books)==set(KEYS)
    indexed=dict(accounts)
    data={k:summarize(k,indexed[k],books[k]) for k in KEYS}
    reconcile(data)
    return data


def test():
    assert best_month({"2025-12":1,"2025-04":1,"2025-08":0})=="2025-04"
    assert best_month({"2025-12":0,"2025-04":-1})==""
    base=[("A",D(0))]*99
    assert windows(base)==(None,)*4
    assert windows(base+[("A",D(0))])==(1,0,0,0)
    assert windows(base+[("B",D(2)),("A",D(1))])==(2,2,1,1)
    assert windows([("A",D(1))]*100)==(1,1,1,0)


def main():
    if not __debug__:
        raise RuntimeError("Use Python with assertions enabled")
    test()
    data=calculate()
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for r in data.values():
        writer.writerow({k:format(v,"f") if isinstance(v,D) else v for k,v in r.items()})
    blob=out.getvalue().encode("utf-8")
    dest=HERE/"Summary.csv"
    if sys.argv[1:]==["--save"]:
        with dest.open("xb") as f:
            f.write(blob)
    assert dest.read_bytes()==blob
    print("54 rows",sum(r["sales"] for r in data.values()),"sales",sum(r["windows"] or 0 for r in data.values()),"windows")
    print("No positive complete month", [k for k,r in data.items() if not r["best_month"]])
    print("No window",sum(r["windows"] is None for r in data.values()))
    print("Summary.csv",digest(blob))


if __name__=="__main__":
    main()
