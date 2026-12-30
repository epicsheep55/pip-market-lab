"""Compare sealed results against the separately produced lead outputs."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rebuild import load,dump

groups={}
def check(group,a,b,tolerance=0.0):
    g=groups.setdefault(group,dict(count=0,max_abs_error=0,exact_checks=0))
    g["count"]+=1
    if tolerance==0 or a is None or b is None:
        assert a==b,(group,a,b)
        g["exact_checks"]+=1
    else:
        assert abs(a-b)<=tolerance,(group,a,b)
        g["max_abs_error"]=max(g["max_abs_error"],abs(a-b))

assert __debug__
spend=load("../Spending.json")
risk=load("Drawdown.json")
for key,values in load("Result.json").items():
    for k,v in values.items():
        check("spending",v,spend[key][k],.00001 if k in ("median_saved","median_end","median_profit","capacity","spend_capacity") else 0)
    for name,other in [("full_but_depleted","spent_savings"),("median_depletion_if_depleted","median_spent_if_depleted"),("max_capacity","max_capacity")]:
        check("depletion_and_maximum",risk["both/"+key][name],spend[key][other],0 if name=="full_but_depleted" else .00001)
own=load("Gains.json")
lead=load("../Holding.json")
recent=load("../Matched.json")
for key,v in own["gains"].items():
    if "matched2016" in key:
        check("matched",v["median"],recent[key.split("/",2)[-1]]["to_june"]["end"],.00001)
    else:
        for k,n in [("median","median"),("n","n"),("hits","target_hits"),("below","losses")]:
            check("holding",v[k],lead[key][n],.00001 if k=="median" else 0)
for key,v in own["comparisons"].items():
    era,cost,rival,other=key.split("/")
    check("relative",v["higher"],lead[f"180/{era}/value/{cost}"]["ahead" if cost==other else "ahead_base"][rival])
for key,v in own["same_size_gross_multiples"].items():
    era,size=key.split("/")
    check("size",v["higher"],lead[f"180/{era}/value/base"]["within_size"][size]["ahead"])
for era,v in own["interaction"].items():
    cell=lead[f"180/{era}/value/base"]
    check("interaction",v["positive"],cell["positive"])
    check("interaction",v["median"],cell["median_interaction"],1e-10)
report=dict(checks=groups,total=sum(g["count"] for g in groups.values()),exact=sum(g["exact_checks"] for g in groups.values()))
print(report)
dump("Comparison.json",report)
