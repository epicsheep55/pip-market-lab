"""Compare independent monthly triggers and identify coincident winning exposures."""
from collections import defaultdict
from decimal import Decimal as D
from datetime import datetime,timedelta
from pathlib import Path
import csv,json

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/"creatives"/"patient"
TRENDS=("annual","both","btc","six")
PANELS=("primary","higher","zero","adverse","optimistic")
def parse(t):return datetime.strptime(t,"%Y-%m-%d %H:%M")
def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def main():
    saved={x["start_utc"]:x for x in rows(HERE/"monthly-support.csv")}
    accounts={(x["account"],x["rule"],x["panel"]):x for x in rows(SOURCE/"accounts.csv")}
    signals=rows(SOURCE/"decisions.csv")
    trades=defaultdict(list)
    for sale in rows(SOURCE/"sales.csv"):
        trades[sale["account"],sale["rule"],sale["panel"]].append(sale)
    assert len(accounts)==210
    checks=0
    for d in signals:
        if d["rule"] not in TRENDS:continue
        k=d["rule"] if d["rule"]!="btc" else "bitcoin"
        expected=saved[d["decision"][:7]][k]
        assert expected in {"True","False"} and d["target"]==str(int(expected=="True")),d
        checks+=1
    assert checks==4*5*2*59
    resets=0
    for y in ("2023","2024","2025","2026"):
        for panel in PANELS:
            keya=(y,"annual",panel)
            keyb=(y,"both",panel)
            def omit(x):return {k:v for k,v in x.items() if k!="rule"}
            assert omit(accounts[keya])==omit(accounts[keyb])
            assert list(map(omit,trades[keya]))==list(map(omit,trades[keyb]))
            resets+=1
    assert resets==20
    reports={}
    for panel in PANELS:
        best={}
        for rule in TRENDS:
            key="continuous",rule,panel
            r=accounts[key]
            sales=trades[key]
            assert r["status"]=="complete" and len(sales)==int(r["sales"])
            assert sum(D(s["contribution"]) for s in sales)==D(r["contribution"])
            best[rule]=max(sales,key=lambda x:D(x["contribution"]))
            assert D(best[rule]["contribution"])==D(r["best_positive"])
        def ending(z):return parse(z["entry"])+timedelta(hours=int(z["hours"]))
        last_in=max(best.values(),key=lambda z:parse(z["entry"]))
        first_out=min(best.values(),key=ending)
        start,finish=parse(last_in["entry"]),ending(first_out)
        overlap=max(0,(finish-start)//timedelta(hours=1))
        entry=D(last_in["entry_price"])
        exit0=D(first_out["exit_price"])
        gross_valid=overlap>0 and finish==parse(first_out["exit_hour"]) and first_out["exit_type"]!="stop"
        parts={}
        for rule,sale in best.items():
            r=accounts["continuous",rule,panel]
            amount=D(sale["quantity_lamports"])/1_000_000_000
            profit=D(r["contribution"])
            gross=(exit0-entry)*amount if gross_valid else None
            part={"entry":sale["entry"],"exit":sale["exit_hour"],"exit_type":sale["exit_type"],
                  "best":str(sale["contribution"]),"trading_total":str(profit),
                  "without_best":str(r["without_best"]),"quantity_lamports":int(sale["quantity_lamports"])}
            if gross_valid:
                part.update(gross_mark_change_in_overlap=str(gross),remainder_after_gross_change=str(profit-gross))
            parts[rule]=part
        reports[panel]={"overlap_start":str(start),"overlap_end":str(finish),"overlap_hours":overlap,
                        "price_at_start":str(entry),"price_at_end":str(exit0) if gross_valid else None,
                        "rules":parts}
    output={"independent_signal_crosschecks":checks,"identical_fresh_year_pairs":resets,
            "coincident_best":reports,"scope":"Fixed-path descriptive overlap of the best completed trades. No refills or recomputation after removing an episode."}
    print(json.dumps(reports["primary"],indent=2),checks,resets)
    print([(p,r["overlap_hours"]) for p,r in reports.items()])
    (HERE/"shared-winners.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
