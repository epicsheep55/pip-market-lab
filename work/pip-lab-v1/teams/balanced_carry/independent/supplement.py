"""Post-scoring crosscheck using a cost bisection and independently rebased months."""
from core import D, TEAM, HERE, digest, need
import json
from math import prod

source = HERE / "Evidence.json"
target = TEAM / "Diagnostics.json"
data = json.loads(source.read_text(encoding="utf8"))["accounts"]
supp = json.loads(target.read_text(encoding="utf8"),parse_float=D)
items = {}


def check(field, actual, expected):
    need(abs(actual-expected)<D("1e-9") if isinstance(actual,D) else actual==expected, field)
    items[field] = expected


for key, code in [("ceiling","ceiling"), ("signed","0"), ("base","0.001"), ("stress","0.003")]:
    last = data[code]["months"][-1]
    check(key, supp["withdrawal_net_if_principal_restored"][key], D(last["remaining"])+D(last["cumulative"])-40000)
rows = data["0"]["months"]
check("months_with_debits",supp["negative_rate_months"],sum(r["negative_events"]>0 for r in rows))
for label, part in [("month_12",rows[:12]), ("year_2",rows[12:]), ("observed",rows)]:
    a,b = D(0),D(100)
    for _ in range(120):
        middle=(a+b)/2
        growth=prod((1+D(r["month_rate"]))/(1+middle/5000) for r in part)
        if growth>1:
            a=middle
        else:
            b=middle
    check(label,supp["flat_cost_per_side_bps"][label],(a+b)/2)
cap=data["ceiling"]["months"]
windows = [dict(start=cap[i]["month"],end=cap[i+11]["month"],balance=prod(
    (1+D(r["month_rate"]) for r in cap[i:i+12]),start=D(40000))) for i in range(len(cap)-11)]
best=max(windows,key=lambda x:x["balance"])
h=supp["best_rebased_12m_ceiling"]
for field,test in [("start_month",best["start"]), ("end_month",best["end"]), ("end_balance",best["balance"]),
                   ("overlapping_windows",len(windows))]:
    check(field,h[field],test)
receipt=dict(agreed=items, windows=windows, sha256={p.name:digest(p) for p in (source,target,HERE/"supplement.py")})
(HERE/"Additional.json").write_text(json.dumps(receipt, default=str, indent=2)+"\n",encoding="utf8")
print(len(items),"additional fields agree")
