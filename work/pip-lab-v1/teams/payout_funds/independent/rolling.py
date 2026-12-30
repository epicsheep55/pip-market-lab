"""Rebuild the overlapping starts independently of the lead's simulation."""
from collections import defaultdict
from fractions import Fraction as F
import json
from stock import inputs, replay, HERE, HASHES, SEED, TARGET, dates, as_float
from rebuild import sell_growth, growth_paths

def outcomes():
    market,dividends=inputs()
    growth=growth_paths()["NVDY"]
    result=[]
    for n in (12,16):
        for start in dates("2023-10",25-n):
            months=dates(start,n+1)
            for bps in (0,10,50):
                c=F(bps,10000)
                for kind in ("NVDY","whole","fraction","whole_stress","fraction_stress"):
                    stressed=kind.endswith("_stress")
                    if stressed and not bps:
                        continue
                    charge=F(1,4) if stressed else 0
                    if kind=="NVDY":
                        path=sell_growth([growth[m] for m in months],months[1:],c,False)
                        all_rows=path["ledger"]
                        realized=unrealized=0
                        pending=F(0)
                    else:
                        path=replay(market,dividends,start,c,charge,kind.startswith("whole"),False,
                                    horizon=n,gain_cut=charge)
                        assert not path["first_missing"]
                        all_rows=[(r["month"],r["draw"],r["remaining"]) for r in path["months"]]
                        realized=sum(r["realized_charge"] for r in path["months"])
                        unrealized=path["months"][-1]["exit_charge"]
                        pending=path["months"][-1]["claim"]*(1-charge)
                    low=min(all_rows,key=lambda v:v[-1])
                    complete=sum(d==TARGET for m,d,w in all_rows)
                    paid=sum(d for m,d,w in all_rows)
                    final=all_rows[-1][-1]
                    strict=complete==n and low[-1]>=SEED
                    terminal=complete==n and final>=SEED
                    assert not strict or terminal
                    result.append(dict(start=start,end=months[-1],months=n,kind=kind,bps=bps,
                               full=complete,paid=paid,final=final,gain=paid+final-SEED,
                               trough=low[-1],trough_month=low[0],strict=strict,terminal=terminal,
                               first_below=next((m for m,d,w in all_rows if w<SEED),None),
                               first_miss=next((m for m,d,w in all_rows if d<TARGET),None),
                               realized_haircut=realized,residual_haircut=unrealized,pending=pending))
    return result

def run():
    results=outcomes()
    groups=defaultdict(list)
    for r in results: groups[f"{r['months']}_{r['kind']}_{r['bps']}"].append(r)
    counts={k:dict(starts=len(v),passes=[r["start"] for r in v if r["strict"]],
              endpoint_only=[r["start"] for r in v if r["terminal"] and not r["strict"]],
              biggest_minimum=max(r["trough"] for r in v),best_end=max(r["final"] for r in v),
              all_paid=sum(r["full"]==r["months"] for r in v)) for k,v in groups.items()}
    print(json.dumps({k:v for k,v in counts.items() if k.endswith("_10")},default=as_float))
    (HERE/"RollingRebuilt.json").write_text(json.dumps(dict(inputs=HASHES,counts=counts,results=results),
                                           indent=2,default=as_float)+"\n",encoding="utf-8")
    return results

if __name__ == "__main__":
    run()
