"""Reconstruct the unchanged broad Monthly calendar from two sealed studies."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import math
import sys

HERE=Path(__file__).resolve().parent
TEAMS=HERE.parent
LAB=TEAMS.parent
PLAN="8219b0aad9e87e770e1593aa481a412931bfed625d971b9779be3527f7381291"
SCHEMA="f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f"
HISTORY={"growing_book":"4af28dae7e7ad6082e0b84c80b9c5eef2b299c1bd26289fb8c8e47e5f76a87e5",
         "later_growth":"6786643318681397b06768c60a385192fefd666099e9bdd606c529da6883bcc8"}
FIRST="2025-08"
YEAR="2026-08"
END="2026-12"
WINDOWS=(("growing_book","validation","explore",FIRST,"2026-02",66),
         ("growing_book","later","validation","2026-02",YEAR,25),
         ("later_growth","extension","later",YEAR,END,21))
SYMBOLS=("BNBUSDT","BTCUSDT","ETHUSDT","SOLUSDT","TAOUSDT","XRPUSDT","ZECUSDT")
HOUR=3600
DAY=86400
UNIT=1_000_000
CENT=10_000
RATES={"lower":(1000,310),"standard":(2000,3100),"higher":(5000,6200)}
OLD_RATE={"lower":"lower","standard":"standard","higher":"stress"}
OLD_STYLE={"moving":"Growth","flat":"Flat"}
PREFIX={"year":YEAR,"full":END}


def check(condition,message="comparison mismatch"):
    if not condition:
        raise ValueError(message)


def runtime():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated
              and sys.flags.no_site and __debug__,"Python 3.12 -B -I -S required")


def digest(body):
    return sha256(body).hexdigest()


def get(path,pin=None):
    check(path==path.resolve() and path.is_file() and path.is_relative_to(LAB)
          and 0<path.stat().st_size<=40_000_000,"input path "+path.name)
    raw=path.read_bytes()
    check(pin is None or digest(raw)==pin,"changed "+path.name)
    return raw


def save(name,body):
    path=HERE/name
    check(path.parent==HERE and path==path.resolve())
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(body)
    check(get(path)==body,"previous evidence differs "+name)
    return digest(body)


def json_bytes(doc):
    return (json.dumps(doc,ensure_ascii=True,allow_nan=False,sort_keys=True,indent=2)+"\n").encode()


def csv_bytes(rows,fields=None):
    writer=StringIO(newline="")
    output=csv.DictWriter(writer,fieldnames=fields or list(rows[0]),lineterminator="\n")
    output.writeheader()
    output.writerows(rows)
    return writer.getvalue().encode()


def first(label):
    return int(datetime.fromisoformat(label+"-01").replace(tzinfo=timezone.utc).timestamp())


def ym(t):
    return datetime.fromtimestamp(int(t),timezone.utc).strftime("%Y-%m")


def iso(t):
    return datetime.fromtimestamp(int(t),timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if t else None


def shift(label,n=1):
    y,m=map(int,label.split("-"))
    y,m=divmod(12*y+m-1+n,12)
    return f"{y:04}-{m+1:02}"


def months(start,end):
    while start<end:
        yield start
        start=shift(start)


def records(name):
    folder=TEAMS/name
    receipt=json.loads(get(folder/"Receipt.json",HISTORY[name]))
    keys=["Calendars.json","Scores.csv","Choices.json","Choices.csv","Positions.csv","Reviews.csv",
          "Controls.json","Accounts.json","Months.csv","Computed.json"]
    if name=="later_growth":
        keys+=["Coverage.json","Checks.json","second_reader/Match.json","counterexample/Match.json"]
    else:
        keys+=["second_reader/Match.json","counterexample/Agreement.json"]
    raw={filename:get(folder/filename,receipt["files"][filename]) for filename in keys}
    pinned=json.loads(raw["Computed.json"])
    for filename,proof in pinned["files"].items():
        if filename in raw:
            check(digest(raw[filename])==proof)
    data={}
    for key,blob in raw.items():
        if key.endswith(".json"):
            data[key]=json.loads(blob)
        else:
            data[key]=[r for r in csv.DictReader(StringIO(blob.decode())) if r["group"]=="majors"]
    check(data["second_reader/Match.json"]["lead"]==digest(raw["Computed.json"]))
    second="counterexample/Match.json" if name=="later_growth" else "counterexample/Agreement.json"
    other=data[second]
    check(other.get("computed",other.get("lead"))==digest(raw["Computed.json"]))
    return data


def all_previous():
    get(HERE/"Plan.md",PLAN)
    get(TEAMS/"moving_size/Schema.md",SCHEMA)
    return {label:records(label) for label in HISTORY}


def eligible(data,phase,label,prior):
    start=first(shift(label,-1))
    cutoff=first(label)
    stored=[r for r in data["Scores.csv"] if (r["phase"],r["month"])==(phase,label)]
    check(len(stored)==12)
    scores={}
    for s in stored:
        role=int(s["role"])
        book=data["Calendars.json"]["calendars"][f"majors/{prior}/{role:02}"]
        check(s["prior_month"]==shift(label,-1) and s["source_phase"]==prior)
        check(book["earliest"]<=start<cutoff<=book["right"])
        known=[e for e in book["events"] if e["decision"]<cutoff and e["observed"]+HOUR<cutoff]
        check(all(e["kind"] in ("stop","time") for e in known))
        sales=[e for e in known if e["observed"]>=start]
        future=[e for e in book["events"] if e["decision"]<cutoff<=e["observed"]+HOUR]
        last=max((e["observed"]+HOUR for e in sales),default=None)
        net=sum(e["net"] for e in sales)
        check(int(s["closed"])==len(sales) and int(s["pending"])==len(future))
        check((int(s["latest_known"]) if s["latest_known"] else None)==last)
        check(s["score"]!="" and int(s["score"])==int(s["known_net"])==net)
        scores[role]=dict(net=net,sales=len(sales),latest=last,pending=len(future))
    check(sorted(scores)==list(range(1,13)))
    positive=[r for r in scores if scores[r]["net"]>0]
    chosen=min(positive,key=lambda r:(-scores[r]["net"],r),default=0)
    check(chosen==data["Choices.json"]["majors/"+phase][label])
    check([int(s["role"]) for s in stored if int(s["chosen"])]==([chosen] if chosen else []))
    return chosen,scores


def timeline(sources):
    actions,decisions,ages,prices,coverage=[],[],{}, {},{}
    for folder,phase,previous,left,right,total in WINDOWS:
        data=sources[folder]
        original=data["Calendars.json"]
        segment=original["controls"]["majors/"+phase]
        check(segment["symbol"]=="SOLUSDT" and segment["left"]==left and segment["right"]==right)
        for price in RATES:
            control=data["Controls.json"]["majors/"+phase+"/"+OLD_RATE[price]]
            check(control["entry_price"]==segment["first"] and control["exit_price"]==segment["last"])
            check(control["entry"]==first(left)+HOUR and control["exit"]==first(right)-HOUR)
        prices[phase]=segment
        stage=[]
        elapsed=(first(right)-first(left))//HOUR
        eligible_rows=[r for r in data["Choices.csv"] if r["phase"]==phase]
        if folder=="growing_book":
            observed=sum(int(r["month_bars_observed"]) for r in eligible_rows)
            expected=sum(int(r["month_bars_expected"]) for r in eligible_rows)
            check(observed==expected==elapsed*7 and all(int(r["month_bars_gaps"])==0 for r in eligible_rows))
        else:
            coverage_record=data["Coverage.json"]
            check(coverage_record["raw_symbol_hours"]==elapsed*7 and coverage_record["missing"]==0)
        coverage[phase]=dict(start=left,end=right,symbol_hours=elapsed*7,missing=0)
        for label in months(left,right):
            prior=previous if label==left else phase
            role,scores=eligible(data,phase,label,prior)
            ref,=[r for r in eligible_rows if r["month"]==label]
            check(int(ref["role"])==role)
            start,stop=first(label),first(shift(label))
            selected=None if role==0 else scores[role]
            entries=[]
            if role:
                book=original["calendars"][f"majors/{phase}/{role:02}"]
                ages[role]=book["duration"]
                for e in book["events"]:
                    if not start<=e["decision"]<stop:
                        continue
                    check(e["kind"] in ("time","stop") and e["symbol"] in SYMBOLS)
                    check(e["ratio"]>0 and math.isfinite(e["ratio"]))
                    check(e["decision"]%(6*HOUR)==0 and e["entry"]==e["decision"]+HOUR)
                    expected=e["entry"]+book["duration"]*HOUR
                    check(e["entry"]<=e["observed"]<=expected<first(right))
                    check((e["kind"]=="time")== (e["observed"]==expected))
                    event=dict(phase=phase,month=label,role=role,decision=e["decision"],symbol=e["symbol"],
                        entry=e["entry"],sale=e["observed"],reason=e["kind"],ratio_hex=e["ratio"].hex(),
                        duration=book["duration"])
                    entries.append(event)
                    stage.append(event)
            check(len(entries)==int(ref["purchases"])==int(ref["scheduled"]))
            decisions.append(dict(phase=phase,month=label,source_phase=prior,prior_month=shift(label,-1),
                role=role,role_name=original["labels"][role-1] if role else "Cash",
                prior_paper_net=selected["net"] if selected else None,
                prior_paper_sales=selected["sales"] if selected else None,
                last_known_utc=iso(selected["latest"]) if selected else None,
                eligible=len(scores),positive=sum(v["net"]>0 for v in scores.values()),
                pending=sum(v["pending"] for v in scores.values()),purchases=len(entries),
                scheduled_sales=int(ref["sales"]),idle=int(ref["idle"]),busy=int(ref["busy"]),
                reviews=int(ref["reviews"]),exposed_hours=int(ref["exposed_hours"]),
                **{f"score_{r:02}":v["net"] for r,v in scores.items()}))
        check(len(stage)==total)
        check(all(e["sale"]<first(right) for e in stage))
        actions.extend(stage)
    check(len(actions)==112 and len(decisions)==16)
    check(all(a["sale"]<b["decision"] for a,b in zip(actions,actions[1:])))
    check(len({e["decision"] for e in actions})==len(actions))
    check([d["month"] for d in decisions]==list(months(FIRST,END)))
    for d in decisions:
        sales=[e for e in actions if ym(e["sale"])==d["month"]]
        check(d["scheduled_sales"]==len(sales))
        check(d["purchases"]+d["idle"]+d["busy"]==d["reviews"])
    controls={}
    for horizon,label in PREFIX.items():
        end_phase="later" if horizon=="year" else "extension"
        p=prices["validation"]["first"]
        q=prices[end_phase]["last"]
        check(min(p,q)>0)
        controls[horizon]=dict(symbol="SOLUSDT",entry=first(FIRST)+HOUR,sale=first(label)-HOUR,
                              opening=p,closing=q,ratio_hex=(q/p).hex())
    return dict(entries=actions,choices=decisions,sol=controls,coverage=coverage,
                boundary_carry={label:sum(e["entry"]<first(label)<=e["sale"] for e in actions)
                                for label in ("2026-02",YEAR,END)})


def previous_only(rows,phase,case,rate):
    return [r for r in rows if r["group"]=="majors" and r["phase"]==phase and r["policy"]=="Monthly"
            and r["sizing"]==OLD_STYLE[case] and r["cost"]==OLD_RATE[rate]]


def verify_history(sources,clock,project):
    stats=Counter()
    for folder,phase,previous,left,right,total in WINDOWS:
        data=sources[folder]
        offers=[o for o in clock["entries"] if o["phase"]==phase]
        for case in OLD_STYLE:
            for rate in RATES:
                old_orders=previous_only(data["Positions.csv"],phase,case,rate)
                old_reports=previous_only(data["Reviews.csv"],phase,case,rate)
                old_months=previous_only(data["Months.csv"],phase,case,rate)
                old_book,=previous_only(data["Accounts.json"],phase,case,rate)
                check([int(r["decision"]) for r in old_reports]==list(range(first(left),first(right),6*HOUR)))
                check([int(r["decision"]) for r in old_reports if r["action"]=="bought"]==
                      [o["decision"] for o in offers])
                check(all(r["action"] in ("bought","cash","occupied","no_start") for r in old_reports))
                check(len(old_orders)==len(offers)==total)
                nominal=project(offers,case,rate,8*UNIT,620000,820000,left,right)
                check(nominal["block"] is None and len(nominal["trades"])==total)
                check(nominal["net"]==old_book["net"] and nominal["end"]==old_book["final"])
                check(nominal["gross"]==old_book["gross"] and nominal["draw"]==old_book["drawdown"])
                for row,order,prior in zip(nominal["trades"],offers,old_orders):
                    check(order["role"]==int(prior["role"]))
                    check(row==[int(prior["decision"]),prior["symbol"],int(prior["entry"]),
                         int(prior["observed"]),prior["kind"],float(prior["ratio"]).hex(),
                         int(prior["settled_before"]),int(prior["stake"]),int(prior["debit"]),
                         int(prior["receipt"]),int(prior["gross"]),int(prior["net"]),int(prior["settled_after"])])
                check(len(nominal["monthly"])==len(old_months))
                for m,prior in zip(nominal["monthly"],old_months):
                    check(m["month"]==prior["month"] and m["opening"]==int(prior["opening_settled"]))
                    check(m["buys"]==int(prior["purchases"]) and m["n"]==int(prior["sales"]))
                    check(m["net"]==int(prior["known_net"]) and m["end"]==int(prior["ending_settled"]))
                    check(m["debits"]==int(prior["debits"]) and m["credits"]==int(prior["receipts"]))
                    check(m["cash_end"]==int(prior["available"]) and m["open_cost"]==m["end"]-m["cash_end"])
                stats["accounts"]+=1
                stats["trades"]+=total
                stats["monthly"]+=len(old_months)
                stats["reviews"]+=len(old_reports)
    check(stats["accounts"]==18 and stats["trades"]==672 and stats["monthly"]==96)
    return dict(stats)
