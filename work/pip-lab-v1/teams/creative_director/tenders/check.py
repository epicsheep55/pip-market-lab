"""Offline reproduction of the PIP-269 tender screen and illustrative cost cases."""
import hashlib
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
WAGE = 40
TARGET = 4000
def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))

def assess(r, cutoff):
    if r["kind"] != "UK7":
        return {"decision": "excluded before scoring"}
    if not (r.get("published") and r.get("buyer") and r.get("start") and r.get("end")):
        return {"decision": "missing fields"}
    published, start, end = (date.fromisoformat(r[k]) for k in ("published","start","end"))
    if published > cutoff or end < start:
        return {"decision": "date error or future publication"}
    days = (end - cutoff).days
    flags = []
    if not r.get("relevant"):
        flags.append("outside scope")
    if not 90 <= days <= 540:
        flags.append("outside dates")
    if r.get("possible_end") and date.fromisoformat(r["possible_end"]) > end:
        flags.append("option requires review")
    if r.get("route") != "open":
        flags.append("route requires review")
    valid = bool(r.get("relevant")) and 90 <= days <= 540
    return dict(decision="planning only" if valid else "withhold",
                remaining_days=days, publication_lead_days=(end-published).days,
                flags=flags, open_bid=False)

def project(p, new, churn, months=16):
    # Expected subscriber mass, no simulated customer observations.
    invoices = []
    active = cash_balance = economic_balance = 0
    rows = []
    for month in range(1,months+1):
        retained = active*(1-churn) if p["frequency"]=="monthly" else 0
        adds = min(new, p["cap_active"]-retained)
        active = retained + adds
        invoices.append(p["price"]*active)
        collected = invoices[month-1-p["lag_months"]] if month>p["lag_months"] else 0
        hours = (p["setup_hours"]*(month==1)+p["fixed_hours"]+
                 p["fulfillment_hours"]*active+p["cac_hours"]*adds)
        fees = collected*p["fee_rate"]
        outflow = p["setup_cash"]*(month==1)+p["fixed_cash"]+p["variable_cash"]*active+p["cac_cash"]*adds
        cash = collected - outflow - fees
        economic = cash - WAGE*hours
        cash_balance += cash
        economic_balance += economic
        rows.append(dict(month=month, active=active, acquired=adds, billed=invoices[-1], collected=collected,
                         fees=fees, cash_cost=outflow, operator_hours=hours, cash_before_labor=cash,
                         economic_net=economic, cash_balance=cash_balance, economic_balance=economic_balance))
    return rows

def total(rows):
    fields = ("billed","collected","fees","cash_cost","operator_hours","cash_before_labor","economic_net")
    result = {k:sum(r[k] for r in rows) for k in fields}
    result.update(mean_economic_net=result["economic_net"]/len(rows),
                  target_months=sum(r["economic_net"]>=TARGET for r in rows),
                  losing_months=sum(r["economic_net"]<0 for r in rows),
                  worst_net=min(r["economic_net"] for r in rows))
    return result

def summarize(p,new,churn):
    rows=project(p,new,churn)
    monthly = p["price"]*(1-p["fee_rate"])-p["variable_cash"]-WAGE*p["fulfillment_hours"]
    after_replacement=monthly-churn*(p["cac_cash"]+WAGE*p["cac_hours"])
    fixed=p["fixed_cash"]+WAGE*p["fixed_hours"]
    steady=min(p["cap_active"],new/churn if churn>0 else p["cap_active"])
    extended=project(p,new,churn,120)
    return dict(new_rate=new,churn=churn, year_one=total(rows[:12]), months_13_16=total(rows[12:]),
                steady_active=steady, steady_net=steady*after_replacement-fixed,
                steady_min_active=math.ceil((TARGET+fixed)/after_replacement) if after_replacement>0 else None,
                required_steady_price_at_cap=(fixed+TARGET+p["cap_active"]*(p["variable_cash"]+
                    WAGE*p["fulfillment_hours"]+churn*(p["cac_cash"]+WAGE*p["cac_hours"])))/(p["cap_active"]*(1-p["fee_rate"])),
                worst_cash_balance=min(r["cash_balance"] for r in rows),
                worst_economic_balance=min(r["economic_balance"] for r in rows),
                first_target_in_120=next((r["month"] for r in extended if r["economic_net"]>=TARGET),None),
                ledger_16=rows)

def tidy(data):
    if isinstance(data,float):
        return round(data, 4)
    if isinstance(data,list):
        return [tidy(v) for v in data]
    if isinstance(data,dict):
        return {k:tidy(v) for k,v in data.items()}
    return data

def run():
    source = read("Notices.json")
    p=read("Model.json")
    cutoff=date.fromisoformat(source["as_of"])
    records=source["records"]
    assert len({r["id"] for r in records})==len(records)
    scored=[dict(design=r["design"], notice=r["id"], link=source["source_prefix"]+r["id"]+"/PDF",
                 **assess(r,cutoff)) for r in records]
    # Artificial boundary checks only. They never enter the observations.
    probe={**records[1],"route":"open"}
    for days, valid in ((89,False),(90,True),(540,True),(541,False)):
        result=assess(dict(probe,end=(cutoff+timedelta(days=days)).isoformat()),cutoff)
        assert (result["decision"]=="planning only")==valid and result["open_bid"] is False
    assert assess(dict(probe,end=None),cutoff)["decision"]=="missing fields"
    assert assess(dict(probe,published="2026-12-30"),cutoff)["decision"].startswith("date error")
    assert assess(dict(probe,possible_end="2027-11-10"),cutoff)["decision"]=="withhold"
    base=summarize(p,p["new_per_month"],p["churn_rate"])
    stressed=summarize(p,p["new_per_month"]/2,p["churn_rate"]*2)
    assert base["ledger_16"][0]["collected"]==0
    assert base["ledger_16"][1]["collected"]==590
    assert max(r["active"] for r in project(p,2,0.05,120)) <= p["cap_active"]
    assert all(abs(r["cash_before_labor"]-r["operator_hours"]*WAGE-r["economic_net"])<1e-7
               for s in (base,stressed) for r in s["ledger_16"])
    checked_files=["Plan.md","Model.json","Plan2.md","Plan3.md","PathCheck.md","Notices.json","check.py"]
    report=tidy(dict(attribution=source["attribution"],licence=source["licence"],as_of=source["as_of"],
        source_hashes={name:hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in checked_files},
        records=scored, empty_queries=source["empty_queries"],
        planning_candidates=sum(r["decision"]=="planning only" for r in scored), income_evidence="none",
        hourly_cost=WAGE, base=base, stress=stressed))
    target=HERE/"Results.json"
    if "--write" in sys.argv:
        target.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n", encoding="utf-8")
    else:
        assert report == read("Results.json"), "Saved results differ"
    for key in ("base","stress"):
        print(key, {k:v for k,v in report[key].items() if k!="ledger_16"})
        for i in (0,11,15):
            print(report[key]["ledger_16"][i])
    print([row for row in scored if "remaining_days" in row])

if __name__=="__main__":
    run()
