"""Compare only completed independent outputs. Never imports the reference implementation."""
import csv,json
from collections import defaultdict
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal

HERE=Path(__file__).resolve().parent
ARCH=HERE.parents[1]/"architecture"
CASES={"no_cost":"zero","primary":"primary","ten_bp":"light","fifty_bp":"heavy",
       "with_stop":"stop","without_lag":"no_delay","sol_stress":"stress","higher_with_stop":"heavy_stop"}

def load(path):return json.loads(path.read_text(encoding="utf-8-sig"))
def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))
def money(x):
    n=Decimal(x)*1_000_000
    assert n==int(n)
    return int(n)
def utc(s):
    return datetime.strptime(s,"%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
def reconcile(transfer):
    folder=ARCH/("transfer" if transfer else "results")
    origin=utc("2025-01-01 00:00" if transfer else "2024-07-01 00:00")
    def index(t):
        delta=utc(t)-origin
        assert delta.total_seconds()%3600==0
        return int(delta.total_seconds()//3600)
    panel=load(HERE/("transfer.json" if transfer else "computed.json"))
    summaries=read(folder/("Transfer-runs.csv" if transfer else "All-runs.csv"))
    days=read(folder/("Transfer-daily.csv" if transfer else "Daily.csv"))
    sales=read(folder/("Transfer-sales.csv" if transfer else "Hypothetical-sales.csv"))
    independent=read(HERE/("transfer-primary.csv" if transfer else "primary.csv"))
    aliases={"no_extra_delay":"no_delay","all_stops":"stop"}
    sims={(r["rule"],aliases.get(r["case"],r["case"])):r for r in panel["results"]}
    errors=[]
    def compare(key,actual,expected):
        if actual!=expected:errors.append((key,actual,expected))
    for row in summaries:
        tag=row["strategy"]+" "+row["case"]
        other=sims[row["strategy"],CASES[row["case"]]]
        for ref,k in [("sales","count"),("profits","wins"),("hours","exposure_hours")]:
            compare(tag+" "+ref,int(row[ref]),other[k])
        for ref,k in [("stops","low"),("forced","forced")]:
            compare(tag+" "+ref,int(row[ref]),other["exit_roles"].get(k,0))
        checks={"gross":other["gross"],"net":other["net"],"end":other["end"],"max_dd":other["drawdown"],
                "first":other["halves"][0],"second":other["halves"][1],"without_best":other["without_best"],
                "without_top_asset":other["net"]-max([0]+list(other["by_asset"].values())),
                "basket_same_hours":other["market"],"basket_close":other["market_close"],
                "vs_basket_close":other["net"]-other["market_close"]}
        if "interval" in other:
            checks.update(interval_low=other["interval"][0],interval_high=other["interval"][1])
        for k,amt in checks.items():
            compare(tag+" "+k,money(row[k]),amt)
    primary={}
    for row in sales:
        if row["case"]!="primary":continue
        key=(row["strategy"],index(row["entry_utc"]))
        assert key not in primary
        primary[key]=row
    assert len(primary)==len(independent)
    for x in independent:
        key=x["rule"],int(x["buy"])
        r=primary[key]
        expect=(r["asset"],index(r["signal_close_utc"])-1,index(r["exit_utc"]),r["reason"],
                *(int(r[k]) for k in ("spent_micro","net_micro","gross_micro","basket_micro","basket_close_micro")))
        observed=(x["symbol"],int(x["decision"]),int(x["sell"]),x["reason"],
                  *(int(x[k]) for k in ("principal","net","gross","market","market_close")))
        compare(key,observed,expect)
        if r["reason"] in ("signal","low"):
            decision=int(x["exit_decision"]) if x["exit_decision"] else int(x["sell"])-1
            compare(key,decision,index(r["exit_trigger_bar_start_utc"]))
    for row in days:
        day=row["day" if transfer else "day_utc"]
        day_idx=(utc(day+" 00:00")-origin).days-31
        compare(row["strategy"]+" "+day,int(row["closing_micro"]),panel["daily_marks"][row["strategy"]][day_idx])
    assert len(days)==sum(len(v) for v in panel["daily_marks"].values())
    comparisons=0
    if transfer:
        audits=read(folder/"Transfer-prices.csv")
        cov=load(HERE/"transfer-coverage.json")
        assert len(audits)==len(primary)
        audit_by_key={(row["rule"],index(row["buy"])):row for row in audits}
        tracker=defaultdict(int)
        for own in independent:
            a=own["rule"]
            key=a,int(own["buy"])
            row=audit_by_key[key]
            for quote in ("USDC","USDT"):
                q=quote.lower()
                other_state,value=cov[a][quote][tracker[a]]
                if other_state=="unavailable":other_state="no_subhour"
                compare((key,quote),other_state,row[q+"_status"])
                compare((key,quote),value,int(row[q+"_net_micro"]) if row[q+"_net_micro"] else None)
                comparisons+=1
            tracker[a]+=1
    return {"case_summaries":len(summaries),"primary_sales":len(primary),"end_of_day_marks":len(days),
             "five_minute_pair_checks":comparisons,"mismatch_count":len(errors),"examples":errors[:5]}

def main():
    evidence={key:reconcile(key=="transfer") for key in ("original","transfer")}
    print(json.dumps(evidence,indent=2))
    assert all(x["mismatch_count"]==0 for x in evidence.values())
    (HERE/"reconciliation.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")

if __name__=="__main__":main()
