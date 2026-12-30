"""Read-only one-share audit on already filtered, clock-uncorroborated receipts."""
from copy import deepcopy
from datetime import datetime
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re


HERE=Path(__file__).resolve().parent
NASDAQ=set("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
ROSTER=NASDAQ|{"TEVA","SPY","VNQ"}
NS=10**9
DAY=86400*NS
USD=("price_change","midpoint_change","half_spreads","fees","entry_cost","proceeds",
     "net","stress_entry_cost","stress_proceeds","stress_net")
FREEZE="2026-12-30T17:14:00.000000000Z"
CAPS=("8","40000")


def insist(ok,reason):
    if not ok:
        raise ValueError(reason)


def clock(stamp):
    insist(type(stamp) is str and len(stamp)==30 and stamp[19]=="." and stamp.endswith("Z")
           and stamp[20:29].isascii() and stamp[20:29].isdigit(),"clock format")
    whole=datetime.strptime(stamp[:19],"%Y-%m-%dT%H:%M:%S")
    seconds=(whole-datetime(2026,12,30)).days*86400+whole.hour*3600+whole.minute*60+whole.second
    return seconds*NS+int(stamp[20:29])


def value(raw):
    insist(type(raw) is str and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?",raw)
           and len(raw)<=64,"decimal")
    return Q(raw)


def members(doc,filtered):
    rows=doc["rows"]
    table={r["symbol"]:r for r in rows}
    roster=ROSTER if filtered else NASDAQ
    insist(set(table)==roster and len(rows)==len(roster),"missing or duplicate row")
    insist(all(r["eligible"] is False for r in rows),"eligibility")
    insist(doc["research_only"] is True and type(doc["orders"]) is int and doc["orders"]==0,"scope")
    if filtered:
        insist(doc["source"]=="Alpaca IEX only" and doc.get("monotonic_ns") is None,
               "requires filtered records without monotonic clocks")
        insist(doc["requested"]==21 and doc["received"]==sum(r["status"]!="missing" for r in rows)
               and doc["recent"]==sum(r["status"]=="recent IEX" for r in rows),"receipt counts")
    return table


def endpoint(row,observed):
    quoted=clock(row["source_utc"]) if "source_utc" in row else None
    age=None if quoted is None else observed-quoted
    if row["status"]!="recent IEX":
        return quoted,age,None
    insist((row["country"],row["currency"],row["venue"],row["primary"])==("US","USD","IEX","XNAS"),
           "listing mismatch")
    insist(quoted is not None and 0<=age<=90*NS and type(row["age_ms"]) is int
           and row["age_ms"]==age//1000000,"invalid filtered timing")
    for key in ("bid_round_lots","ask_round_lots"):
        insist(type(row[key]) is int and 1<=row[key]<=10**9,"invalid size")
    a,b=value(row["ask"]),value(row["bid"])
    insist(Q(1,1000000)<=b<a<=10000000,"invalid spread")
    insist(value(row["spread_bps"])*100==round(2000000*(a-b)/(a+b)),"spread label")
    return quoted,age,(a,b)


def expected(left,right):
    a,b=left
    c,d=right
    movement=(c+d-a-b)/2
    spread=(a-b+c-d)/2
    gross=movement-spread
    insist(gross==d-a,"spread counted twice")
    fees=2+(a+d)/2000
    opening=1+a*Q(2001,2000)
    change=gross-fees
    stressed_buy=(3*a-b)/2
    stressed_sell=(3*d-c)/2
    initial=1+stressed_buy*Q(501,500)
    stressed=None if stressed_sell<=0 else stressed_sell-stressed_buy-2-(stressed_buy+stressed_sell)/500
    return dict(price_change=gross,midpoint_change=movement,half_spreads=spread,fees=fees,
                entry_cost=opening,proceeds=opening+change,net=change,stress_entry_cost=initial,
                stress_proceeds=None if stressed is None else initial+stressed,stress_net=stressed)


def audit(first_quotes:dict,second_quotes:dict,report:dict):
    """Return aggregate counts only. Divergence or an invalid parsed packet fails closed."""
    raw=(first_quotes,second_quotes)
    source=[members(doc,True) for doc in raw]
    rows=members(report,False)
    insist(report["eligible"] is False and report["indicative_only"] is True and
           type(report["verified_fills"]) is int and report["verified_fills"]==0,"non-research claim")
    observed=[p["observed_utc"] for p in raw]
    receipts=list(map(clock,observed))
    wall=receipts[1]-receipts[0]
    insist(report["observed_utc"]==observed and report["monotonic_gap_ns"] is None and
           report["receipt_gap_ns"]==wall and report["rule_utc"]=="2026-12-30T17:14:00Z","receipt timing")
    fit=dict.fromkeys(CAPS,0)
    matched=descriptive=stressed=checked=0
    for key,out in rows.items():
        (t,x,q),(u,y,r)=[endpoint(frame[key],time) for frame,time in zip(source,receipts)]
        gap=u-t if u is not None and t is not None else None
        insist(out["age_ns"]==[x,y] and out["source_gap_ns"]==gap,"source timing")
        paired=q is not None and r is not None
        valid=False
        if paired:
            times=receipts+[t,u]
            valid=(gap>=900*NS and wall>=900*NS and max(x,y)<=30*NS and min(times)>clock(FREEZE)
                   and min(times)//DAY==max(times)//DAY in (0,1)
                   and all(52200*NS<=z%DAY<75600*NS for z in times))
        insist(out["matched"] is paired and out["descriptive"] is valid,"date or pair gate")
        insist(out["supported"] is False and out["tighter"] is False and
               out["status"]==("descriptive" if valid else "held"),"promotion")
        matched+=paired
        descriptive+=valid
        model=expected(q,r) if valid else dict.fromkeys(USD,None)
        for field in USD:
            if model[field] is None:
                insist(out[field] is None,"unavailable value reported")
            else:
                insist(value(out[field])==model[field],"incorrect "+field)
                checked+=1
        stressed+=model["stress_net"] is not None
        insist(set(out["budgets"])==set(CAPS),"budget coverage")
        for cap in CAPS:
            b=out["budgets"][cap]
            nominal=model["entry_cost"]<=int(cap) if valid else None
            adverse=model["stress_entry_cost"]<=int(cap) if valid else None
            insist(b["affordable"] is nominal and b["stress_affordable"] is adverse,"cost cap")
            insist(b["supported"] is False and b["resilient"] is False,"budget promotion")
            fit[cap]+=nominal is True
    counts=dict(requested=18,matched=matched,descriptive=descriptive,held=18-descriptive,
                supported=0,tighter=0)
    summary=report["summary"]
    insist(all(type(summary[k]) is int and summary[k]==v for k,v in counts.items()),"summary")
    for cap in CAPS:
        expected_cap=dict(affordable=fit[cap],supported=0,resilient=0,positive=0,flat=0,negative=0,
                          unknown_or_unsupported=18)
        insist(summary["by_budget"][cap]==expected_cap,"funded summary")
    counts["rows"]=counts.pop("requested")
    return dict(**counts,stress_known=stressed,checked_money_fields=checked,affordable=fit,
                eligible=False,orders=0,verified_fills=0)


def check():
    """Test the independent checker on synthetic inputs only."""
    v2=HERE.parents[1]/"v2"
    fixture=v2/"residual/fixture.py"
    program=v2/"analyze.py"
    need={"fixture.py":"b15bc4faff5aa3b79c57705804d6fc169e5e5546f539c2cded397979864def1c",
          "analyze.py":"5b78f32309cfa0d02f6b58926c61804e9ece9a19feaba6405ff06a2556152296"}
    for f in (fixture,program):
        insist(sha256(f.read_bytes()).hexdigest()==need[f.name],"source changed")
    make=run_path(str(fixture))["fixture"]
    analyze=run_path(str(program))["analyze"]
    def sample(data,i):
        return next(r for r in data[i]["rows"] if r["symbol"]=="AAPL")
    def set_pair(data,i,bid,ask):
        b,a=Q(bid),Q(ask)
        bp=round(2000000*(a-b)/(a+b))
        sample(data,i).update(bid=bid,ask=ask,spread_bps=f"{bp//100}.{bp%100:02d}")
    def replay(data):
        return audit(*data,analyze(*data))
    normal=make()
    detail=analyze(*normal)
    reference=audit(*normal,detail)
    insist(reference["descriptive"]==1 and reference["checked_money_fields"]==10,"baseline")
    tiny=make()
    set_pair(tiny,0,"4.98","5")
    set_pair(tiny,1,"8","8.02")
    positive=analyze(*tiny)
    priced=next(r for r in positive["rows"] if r["symbol"]=="AAPL")
    insist(priced["net"]=="0.9935" and priced["stress_net"]=="0.954","ticket comparison")
    found=audit(*tiny,positive)
    insist(found["supported"]==0 and found["affordable"]["8"]==1,"positive but unsupported")
    unknown=deepcopy(tiny)
    set_pair(unknown,1,"8","24")
    reduced=replay(unknown)
    insist(reduced["stress_known"]==0 and reduced["checked_money_fields"]==8,"missing stress")
    short=make()
    sample(short,1).update(source_utc="2026-12-30T18:14:59.999999999Z")
    insist(replay(short)["descriptive"]==0,"one ns too short")
    absent=make()
    missing=sample(absent,1)
    missing.clear()
    missing.update(symbol="AAPL",primary="XNAS",country="US",venue="IEX",currency="USD",
                   status="missing",eligible=False)
    absent[1].update(received=0,recent=0)
    insist(replay(absent)["checked_money_fields"]==0,"missing exit")
    rejected=[]
    for key in (*USD,"missing_filled","eligibility","timing_support","monotonic_gap",
                "budget_support","funded_sign","invented_resilience","receipt_gap"):
        bad=deepcopy(positive)
        active=next(r for r in bad["rows"] if r["symbol"]=="AAPL")
        missing=next(r for r in bad["rows"] if r["symbol"]!="AAPL")
        if key in USD:
            active[key]="0.000000000000001"
        elif key=="missing_filled":
            missing["net"]="0"
        elif key=="eligibility":
            active["eligible"]=True
        elif key=="timing_support":
            active["supported"]=True
        elif key=="monotonic_gap":
            bad["monotonic_gap_ns"]=900*NS
        elif key=="budget_support":
            active["budgets"]["8"]["supported"]=True
        elif key=="funded_sign":
            bad["summary"]["by_budget"]["40000"]["positive"]=1
        elif key=="invented_resilience":
            active["budgets"]["40000"]["resilient"]=True
        else:
            bad["receipt_gap_ns"]+=1
        try:
            audit(*tiny,bad)
        except ValueError:
            rejected.append(key)
        else:
            raise AssertionError(key)
    return dict(synthetic=True,orders=0,sources=need,consistent_cases=5,reference=reference,
                rejected=rejected,positive_without_support=found)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
