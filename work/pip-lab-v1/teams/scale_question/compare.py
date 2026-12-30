"""Verify the lead's saved analysis against an implementation built from monthly archives."""
from datetime import datetime, UTC
from pathlib import Path
import sys
from collections import Counter

sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import ROOT,sha,record,load,inputs,check,csv_read

OTHER=ROOT/"crosscheck"
BASE=("window","case","rate")


def guarantee(create):
    inputs()
    refs={}
    for folder in (ROOT,OTHER):
        for name in ("Receipt.json","Code.json"):
            receipt=load(folder/name)
            for file,value in receipt.get("calculation",receipt)["sha256"].items():
                check(sha(folder/file)==value,"receipt mismatch "+file)
            refs[(folder/name).relative_to(ROOT).as_posix()]=sha(folder/name)
    refs.update({k:sha(ROOT/k) for k in ("compare.py","preflight/first_compare.py","preflight/Correction.md")})
    path=ROOT/"ReviewSeal.json"
    if create and not path.exists():
        record(path.name,dict(utc=datetime.now(UTC).isoformat(),sha256=refs))
    check(load(path)["sha256"]==refs,"comparison inputs")


def key(r,labels=BASE):
    return tuple(r[k] for k in labels)


def by(folder,item,labels=BASE):
    obj=load(folder/(item+".json"))
    result={key(row,labels):row for row in obj}
    check(len(obj)==len(result),"duplicate "+item)
    return result


def verify():
    compared=Counter()
    def eq(v,w,what):
        check(type(v) is type(w) and v==w,what+" "+repr(v)+" differs from "+repr(w))
        compared[what]+=1
    exact={}
    for name in ("Original.json","Accounts.json","Monthly.json","Slippage.json"):
        x,y=ROOT/name,OTHER/name
        check(x.read_bytes()==y.read_bytes(),name+" bytes")
        exact[name]=sha(x)
        compared[name]=sum(len(v) for v in load(x))
    ledger=csv_read(ROOT/"Sales.csv")
    replica=by(OTHER,"Sales",BASE+("decision",))
    check(len(ledger)==len(replica)==2976,"repeated ledger rows")
    for r in ledger:
        row=replica[key(r)+(int(r["decision"]),)]
        for name,value in row.items():
            actual=(int(r["net"])+2*int(r["f"]) if name=="base" else
                    int(r[name]) if type(value) is int else r[name])
            eq(actual,value,"ledger")
    scale=by(OTHER,"Bridge",("window","rate"))
    for r in load(ROOT/"Scaling.json"):
        row=scale[r["window"],r["rate"]]
        for name,ref in (("small_net","small_net"),("idle_net","idle_net"),("scaled_net","scaled_net"),
                         ("fixed_difference","fixed_saved"),("flooring_difference","floor_residual")):
            eq(r[name],row[ref],"scale")
        eq(r["naive_net_times_5000"],row["small_net"]*row["factor"],"scale")
    def compare_budget(a,b):
        if a is None or b is None:
            eq(a,b,"empty cap")
            return
        for k in ("n","net","budget_end"):
            eq(a[k],b[k],"budget")
        for d,e in (("decision","first_block"),("cash","before_block")):
            eq(a["first_failure"][d] if a["first_failure"] else None,b[e],"budget")
    other=by(OTHER,"Details")
    largest=0.
    for r in load(ROOT/"Details.json"):
        alt=other[key(r)]
        for k,v in (("arithmetic_end","arithmetic_end"),("original_caps_compatible","original_caps_allow_size"),
                    ("fixed_cost","fixed_total"),("proportional_cost","proportional_total"),
                    ("equals_one","equal_one"),("equals_fixed","equal_fixed"),("flat_months","flat_months")):
            eq(r[k],alt[v],"account details")
        eq(r["settled_gain_percent"]["reaches_compound_target"],alt["meets_six_month_target"],"compound target")
        for k,v in (("constant_monthly_pct","monthly_equivalent"),("six_month_pct","actual_fraction")):
            gap=abs(float(r["settled_gain_percent"][k])-100*alt[v])
            largest=max(gap,largest)
            check(gap<1e-10,"derived percentages")
            compared["derived percentages"]+=1
        for mode,cut in r["cuts"].items():
            y=alt["removed"]["literal_month" if mode=="literal" else mode]
            compare_budget(cut,y)
            for a,b in (("gain","removed"),("count_100","meets_count"),("above_sol","above_sol"),("above_cash","above_cash")):
                eq(cut[a],y[b],"omissions")
    rowkey=BASE+("mode",)
    limits=by(OTHER,"Tolerance",rowkey)
    for i,row in by(ROOT,"Tolerance",rowkey).items():
        compare_budget(row["pass"],limits[i]["passing"])
        compare_budget(row["fail"],limits[i]["failing"])
    joint=by(OTHER,"Common",("case","rate","mode"))
    for path in load(ROOT/"Both.json"):
        for mode,test in path["tests"].items():
            alt=joint[path["case"],path["rate"],mode]
            eq(test["common_extra_q"],alt["extra_q"],"paired limits")
            eq(test["budgets_at_limit"],alt["limits_funded"],"paired limits")
            for w,data in alt["outcomes"].items():
                compare_budget(test["at_common_limit"].get(w),data["common_cap"])
    rejected=0
    for x,y in ((0,None),(True,1),("7",7),(125,124),(None,False)):
        try:
            eq(x,y,"mutation")
        except ValueError:
            rejected+=1
    check(rejected==5,"mutation rejection")
    proof=dict(seal=sha(ROOT/"ReviewSeal.json"),byte_identical=exact,matched_fields=dict(compared),total=sum(compared.values()),
               max_percentage_point_difference=largest,percentage_point_tolerance=1e-10,rejected_mutations=rejected,
               differences_outside_tolerance=0)
    record("Agreement.json",proof)
    print(proof)


if __name__=="__main__":
    check(sys.argv[1:] in (["seal"],["run"]),"seal or run")
    guarantee(sys.argv[1]=="seal")
    if sys.argv[1]=="run":
        verify()
