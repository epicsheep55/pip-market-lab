"""Check all direct-stock withdrawals and the October comparison paths."""
from collections import Counter
from hashlib import sha256
from fractions import Fraction as F
from calendar import monthrange
import json
from stock import run, inputs, replay, SEED, TARGET, ROOT, HERE, read, as_float

def close(m):
    return m+"-"+str(monthrange(*map(int,m.split("-")))[1])

counts=Counter()
diff=[]
def check(section,place,actual,**expected):
    for k,v in expected.items():
        counts[section]+=1
        precision=(8 if k in {"entry_shares","shares_left","shares_sold"} else
                   6 if k in {"cash","distribution_received","unpaid","sale_cost",
                              "dividends_received","pending","cash_left"} else 2)
        a=actual[k]
        if v is None or isinstance(v,(str,bool)) or a is None:
            good=a==v
        else:
            good=abs(F(str(a))-v)<=F(1,2*10**precision)+F(1,10**10)
        if not good:
            diff.append(dict(case=place,field=k,expected=v,observed=a))

def verify():
    rebuilt=run()
    series,dividends=inputs()
    summary=json.loads((ROOT/"Stock.json").read_text(encoding="utf-8"))
    actual=summary["simulations"]
    assert not summary["authorization"] and summary["actual_trades"]==0
    outputs={}
    for r in read("StockSales.csv"):
        key=r["scenario"],r["start"][:7],r["fraction"],r["floor"],r["month"]
        assert key not in outputs
        outputs[key]=r
    assert len(outputs)==summary["rows"]==rebuilt["rows"]
    for name,h in summary["hashes"].items():
        check("hashes",name,{"digest":sha256((ROOT/name).read_bytes()).hexdigest()},digest=h)
    cases={"free":0,"base":10,"higher":50,"haircut":10}
    for path,r in rebuilt["paths"].items():
        start,scenario,holding,protection=path.split("_")
        fractional=holding=="fraction"
        floor=SEED if protection=="floor" else 0
        label="_".join([start[:4],scenario,"fractional" if fractional else "whole",str(floor)])
        test=actual.pop(label)
        cost=F(cases[scenario],10000)
        q=r["opening_shares"]
        entry_fee=cost*q*series[start]
        cut=F(1,4) if scenario=="haircut" else 0
        check("entry",path,test,entry=close(start),entry_shares=q,residual=r["opening_cash"],
              entry_fee=entry_fee,fractions=fractional,withdrawal_floor=floor,
              calendar_months=len(r["months"]),missing_month=r["first_missing"])
        for v in r["months"]:
            key=scenario,start,str(int(fractional)),str(floor),v["month"]
            row=outputs.pop(key)
            check("monthly",key,row,raw_mark=v["price"],distribution_received=v["dividend"],
                  unpaid=v["claim"]*(1-cut),net_before=v["before"],shares_sold=v["sold"],
                  sale_cost=v["fee"],paid_out=v["draw"],gap=TARGET-v["draw"],shares_left=v["left"],
                  cash=v["cash"],net_left=v["remaining"])
        assert set(test["checkpoints"])==set(r["checkpoints"])
        for h,d in r["checkpoints"].items():
            branch=r["months"][:int(h)]
            last=branch[-1]
            check("summary",(path,h),test["checkpoints"][h],end=close(last["month"]),
                  full_checks=d["full"],paid=d["payout"],remaining=d["remaining"],
                  pending=last["claim"]*(1-cut),first_miss=d["first_miss"],first_below_40k=d["first_below"],
                  first_zero=next((v["month"] for v in branch if v["remaining"]==0),None),
                  profit_with_sale=d["gain"],fees_including_exit=d["fees"]+entry_fee+last["left"]*last["price"]*cost,
                  dividends_received=d["dividends"],sales=sum(x["sold"]>0 for x in branch),
                  cash_left=last["cash"],shares_left=last["left"],lowest=d["low"],lowest_month=d["low_month"])
    assert not outputs and not actual
    # Locate the local first-year cost boundary with 97 shares acquired and eight sold in November.
    purchase=97*series["2023-10"]
    exposure=8*series["2023-11"]+89*series["2023-12"]
    c=(exposure-purchase+89*F(".04")-8000)/(purchase+exposure)
    boundary={}
    for rate in [F(".003"),c,F(".0031")]:
        path=replay(series,dividends,"2023-10",rate,0,True,False)
        assert path["opening_shares"]==97 and path["months"][0]["sold"]==8
        assert path["checkpoints"]["12"]["low_month"]=="2023-12"
        boundary[str(float(rate*10000))]=path["checkpoints"]["12"]["low"]
    assert list(boundary.values())[1]==SEED
    result=dict(sha256={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in ("Stock.json","StockSales.csv")},
                cases=len(rebuilt["paths"]),observations=rebuilt["dates"],monthly_rows=rebuilt["rows"],
                checks=dict(counts),total=sum(counts.values()),mismatches=diff,
                dec_2023_low_by_cost_bps=boundary)
    print(json.dumps(result,default=as_float)[:1800])
    (HERE/"StockComparison.json").write_text(json.dumps(result,indent=2,default=as_float)+"\n",encoding="utf-8")
    assert not diff

if __name__=="__main__":
    verify()
