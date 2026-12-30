"""Check the rolled horizons, entry and dividend timing, and sale-by-sale gain charges."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
import json
from rolling import run, HERE, inputs, replay, as_float
from stock import block,read,ROOT
from stock_compare import close

counts=Counter()
discrepancies=[]

def check(section,label,actual,**expected):
    for k,v in expected.items():
        counts[section]+=1
        got=actual[k]
        if got=="": got=None
        if isinstance(v,bool) and got in ("True","False"): got=got=="True"
        if got is None or v is None or isinstance(v,(list,str,bool)):
            good=got==v
        else:
            digits=6 if k in ("basis","cash","paid_dividend","sale_gain_haircut","terminal_gain_haircut") else 2
            good=abs(F(str(got))-v)<=F(1,2*10**digits)+F(1,10**9)
        if not good:
            discrepancies.append(dict(where=label,field=k,actual=got,expected=v))

def validate():
    rebuilt=run()
    prices,dividends=inputs()
    summary=json.loads((ROOT/"Challenge.json").read_text(encoding="utf-8"))
    assert summary["overlapping"] and not summary["independent_trials"] and not summary["trading_authority"]
    for filename,h in summary["hashes"].items():
        check("hash",filename,{"h":sha256((ROOT/filename).read_bytes()).hexdigest()},h=h)
    starts={(r["model"],r["scenario"],int(r["horizon"]),r["entry"]):r for r in read("Starts.csv")}
    stress={(r["scenario"],int(r["horizon"]),r["entry"],r["month"]):r for r in read("GainStress.csv")}
    aggregates={(r["model"],r["scenario"],int(r["horizon"])):r for r in summary["aggregate"]}
    assert (len(starts),len(stress),len(aggregates))==(242,600,22)
    groups=defaultdict(list)
    for d in rebuilt:
        if d["kind"]=="fraction_stress": continue
        name={"NVDY":"NVDY_reinvested","whole":"NVDA_whole","fraction":"NVDA_fractions",
              "whole_stress":"NVDA_gain_stress"}[d["kind"]]
        scenario={0:"free",10:"base",50:"higher"}[d["bps"]]
        h=d["months"]
        origin=d["start"]
        entry=close(origin)
        key=(name,scenario,h,entry)
        check("starts",key,starts.pop(key),end=close(d["end"]),full_checks=d["full"],paid=d["paid"],
              first_miss=d["first_miss"],remaining=d["final"],first_below_40k=d["first_below"],
              lowest=d["trough"],lowest_month=d["trough_month"],pending=d["pending"],
              end_40k_and_paid=d["terminal"],every_40k_and_paid=d["strict"])
        groups[key[:3]].append(d)
        if name!="NVDA_gain_stress": continue
        fee=F(d["bps"],10000)
        path=replay(prices,dividends,origin,fee,F(1,4),True,False,horizon=h,gain_cut=F(1,4))
        for row in path["months"]:
            m=row["month"]
            label=(scenario,h,entry,m)
            basis=prices[origin]*(1+fee)*block(m)/block(origin)
            check("stress",label,stress.pop(label),basis=basis,mark=row["price"],units_sold=row["sold"],
                  units_left=row["left"],cash=row["cash"],paid_dividend=row["dividend"],
                  sale_gain_haircut=row["realized_charge"],terminal_gain_haircut=row["exit_charge"],
                  paid=row["draw"],remaining=row["remaining"])
    for key,group in groups.items():
        check("aggregate",key,aggregates.pop(key),windows=len(group),
              all_checks=sum(r["full"]==r["months"] for r in group),
              checks_plus_terminal=sum(r["terminal"] for r in group),
              checks_plus_each_month=sum(r["strict"] for r in group),
              entries=[close(r["start"]) for r in group if r["strict"]])
    assert not starts and not stress and not aggregates
    report=dict(sha256={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in ("Challenge.json","Starts.csv","GainStress.csv")},
                starts=242,stress_rows=600,groups=22,checks=dict(counts),total=sum(counts.values()),mismatches=discrepancies)
    (HERE/"RollingComparison.json").write_text(json.dumps(report,indent=2,default=as_float)+"\n",encoding="utf-8")
    print(json.dumps(report,default=as_float)[:1450])
    assert not discrepancies

if __name__=="__main__":
    validate()
