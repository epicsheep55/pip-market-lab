"""Challenge the 2025 GE-only substitution without accumulating omission effects."""
from pathlib import Path
import importlib.util
import json

HOME = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dist",HOME/"distribution.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)
a,p = d.a,d.p
a.fixed(HOME/"Adverse.md","bf620ce5e0bd0caed32bcd4f071ea382debc046d6d724dea3296f4d6a1237b99")
a.fixed(HOME/"Distribution.json","8d4bb7fc4f1ee8a5a5c15b34d00270f72376e34a68d83e79aba28133c1d6e81e")
a.fixed(HOME/"adverse.py")
cases, monthly, omissions, completed, repeat = [], [], [], [], []
for cost,rate in p.COSTS.items():
    hist = [row["alternative"] for row in d.records if row["cost"] == cost and int(row["months"]) == 12]
    a.ensure(len(hist) == 115, "windows")
    repeat.append(dict(cost=cost, consecutive_pairs=len(hist)-12,
                       initial_hits_with_followup=sum(v>=88000 for v in hist[:-12]),
                       repeats=sum(x>=88000 and y>=88000 for x,y in zip(hist,hist[12:])),
                       unavailable_after_hit=sum(v>=88000 for v in hist[-12:])))
    for start,n,goal in (("2025-03",16,104000),("2025-07",12,88000)):
        def run(skip):
            plan={y:{s:w for s,w in t.items() if (y,s) not in skip} for y,t in d.new.items()}
            return p.run(d.spans,"drift",plan,cost,d.index[start],n)
        acc, months, lots=run([])
        tag=dict(cost=cost,start=start)
        monthly.extend(dict(start=start, **r) for r in months)
        completed.extend(dict(start=start, **r) for r in lots)
        a.ensure(months[-4]["month"]=="2026-03","Q2 start")
        gain=acc["cash"]-months[-4]["closing"]
        top=max(lots,key=lambda r:r["net"])
        low=min(lots,key=lambda r:r["net"])
        chips=[l for l in lots if l["ticker"] in ("MU","INTC")]
        a.ensure(len(chips)==2 and all(l["sales"]==1 and l["exited"]=="2026-06-30" for l in chips),"sales")
        sensitivity=sum(l["received"]+1 for l in chips)
        cases.append(dict(**tag, cash=acc["cash"], goal=goal, drawdown=acc["drawdown"],
                          last_quarter_gain=gain, last_quarter_share_pct=100*gain/acc["net"],
                          worst_month=acc["worst_month"], worst_net=acc["worst_net"],
                          losing=acc["loss_months"], gains_4000=acc["goal_months"],
                          closures=acc["closures"], best=top["ticker"], best_net=top["net"],
                          worst=low["ticker"], weakest_net=low["net"],
                          chip_down_to_goal_pct=100*(acc["cash"]-goal)/sensitivity))
        for skip in [[(y,s)] for y in (2025,2026) for s in d.new[y]] + [[(2026,"MU"),(2026,"INTC")]]:
            alt=run(skip)[0]
            omissions.append(dict(**tag,removed="+".join(f"{y}:{s}" for y,s in skip),
                                  cash=alt["cash"], delta=alt["cash"]-acc["cash"],hit=alt["cash"]>=goal))
files={name:a.record(name,data) for name,data in (("Adverse.csv",cases),("AlternateMonths.csv",monthly),
       ("AlternateLots.csv",completed),("AlternateOmissions.csv",omissions))}
print(a.record("Adverse.json",dict(inputs=a.FILES,outputs=files,repeat=repeat)))
